"""Optional support for capturing, choosing and resuming work."""

import json
import re
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from adhd_hub.ai_client import ai_configured, normalize_openai_model_id, post_chat_completion
from adhd_hub.models import EnergyLevel, ThreadStatus, ThreadUpsert
from adhd_hub.overlap import concepts, tokenize


class Capture(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)
    done: bool = False
    auto_assign: bool = False


class Plan(BaseModel):
    energy: EnergyLevel
    minutes: int | None = Field(default=None, ge=1, le=1440)
    branch: str = Field(default="", max_length=200)
    commit: str = Field(default="", max_length=100)
    files: str = Field(default="", max_length=1500)
    decisions: str = Field(default="", max_length=2000)
    completed: str = Field(default="", max_length=1000)


def capture(service, payload):
    # A repeated thought must never reopen or complete an existing thread.
    slug = "unclassified"
    if payload.auto_assign and not payload.done:
        hits = service.check_overlap(payload.text).hits
        matches = {
            hit.thread.project_slug
            for hit in hits
            if hit.score >= 0.45 and hit.thread.project_slug not in (None, "unclassified")
        }
        if len(matches) == 1:
            project = service.store.get_project(matches.pop())
            if project and not project.archived_at and project.default_work_source == "local":
                slug = project.slug
    thread = service.upsert_thread(
        ThreadUpsert(
            id=uuid4().hex,
            summary=payload.text,
            project_slug=slug,
            status=ThreadStatus.done if payload.done else ThreadStatus.open,
            source_tool="brain-dump",
        )
    )
    return {"id": thread.id, "summary": thread.summary, "project": thread.project_slug}


def handoff(service, thread_id):
    thread = service.store.get_thread(thread_id)
    if not thread:
        raise ValueError("Unknown thread")
    plan = json.loads(service.store.get_meta("support:" + thread_id) or "{}")
    return {
        **thread.model_dump(
            mode="json",
            include={
                "id",
                "project_slug",
                "summary",
                "goal",
                "focus",
                "resume_step",
                "next_steps",
                "blocked_reason",
                "status",
                "energy",
                "updated_at",
            },
        ),
        **plan,
    }


def choices(service, energy=None, minutes=None):
    levels = [EnergyLevel.low, EnergyLevel.medium, EnergyLevel.high, EnergyLevel.unknown]
    estimates = service.store.support_estimates()
    rows = []
    for t in service.list_open_threads(limit=500):
        duration = estimates.get(t.id)
        if energy and levels.index(t.energy) > levels.index(energy):
            continue
        if minutes and (not duration or duration > minutes):
            continue
        rows.append(
            {
                "id": t.id,
                "summary": t.summary,
                "project": t.project_slug,
                "energy": t.energy,
                "minutes": duration,
                "blocked": bool(t.blocked_reason),
            }
        )
    rows.sort(key=lambda t: (t["blocked"], t["minutes"] or 1441, levels.index(t["energy"])))
    return rows


def drift(service, thread_id, activity):
    t = handoff(service, thread_id)
    goal = t["goal"] or t["summary"]
    anchors = " ".join(filter(None, [goal, t["focus"], t["resume_step"], *t["next_steps"]]))
    current = concepts(tokenize(activity))
    target = concepts(tokenize(anchors))
    return {
        "goal": goal,
        "possible_drift": bool(target and len(current) >= 2 and not current & target),
    }


def breakdown(service, thread_id, use_ai=False):
    t = handoff(service, thread_id)
    goal = t["goal"] or t["summary"]
    if use_ai and ai_configured(service.settings):
        s = service.settings
        body = {
            "model": normalize_openai_model_id(s.ai_model or "llama3.2"),
            "max_tokens": 400,
            "messages": [
                {
                    "role": "system",
                    "content": "Split the supplied goal into three concrete small actions. Same language. One action per line, plain text only.",
                },
                {"role": "user", "content": goal[:1500]},
            ],
        }
        try:
            with httpx.Client() as client:
                response = post_chat_completion(
                    s.ai_base_url,
                    s.ai_api_key or "",
                    body,
                    timeout=s.ai_timeout_seconds or 30,
                    client=client,
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                steps = [line.strip()[:300] for line in content.splitlines() if line.strip()]
                if len(steps) >= 2:
                    return {"source": "AI", "steps": steps[:3]}
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass
    parts = [
        x.strip()
        for x in re.split(r"[,;\n]|\s+(?:und dann|dann|then|and|und)\s+", goal, flags=re.IGNORECASE)
        if x.strip()
    ]
    steps = list(dict.fromkeys(filter(None, [t["resume_step"], *t["next_steps"]])))
    if len(steps) < 2:
        steps.extend(
            parts
            if len(parts) > 1
            else [
                f"Define one observable success criterion for “{goal}”.",
                t["focus"] or f"Try the smallest change toward “{goal}” for five minutes.",
                "Check the result against the criterion and record the next action.",
            ]
        )
    return {"source": "local", "steps": list(dict.fromkeys(steps))[:3]}


def support_router(service, auth):
    router = APIRouter(prefix="/support", dependencies=[Depends(auth)])

    @router.post("/capture")
    def add(payload: Capture):
        return capture(service, payload)

    @router.get("/choices")
    def candidates(
        energy: EnergyLevel | None = None, minutes: int | None = Query(None, ge=1, le=1440)
    ):
        return choices(service, energy, minutes)

    @router.get("/today")
    def today(timezone: str = "UTC"):
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(422, "Unknown timezone") from None
        return service.store.support_done(zone, datetime.now(zone).date())

    @router.get("/{thread_id}")
    def detail(thread_id: str):
        try:
            return handoff(service, thread_id)
        except ValueError:
            raise HTTPException(404, "Unknown thread") from None

    @router.put("/{thread_id}")
    def save(thread_id: str, plan: Plan):
        detail(thread_id)
        service.store.save_support(thread_id, plan.energy, plan.model_dump(exclude={"energy"}))
        return detail(thread_id)

    @router.post("/{thread_id}/steps")
    def steps(thread_id: str, use_ai: bool = False):
        detail(thread_id)
        return breakdown(service, thread_id, use_ai)

    @router.post("/{thread_id}/drift")
    def check(thread_id: str, payload: Capture):
        detail(thread_id)
        return drift(service, thread_id, payload.text)

    return router
