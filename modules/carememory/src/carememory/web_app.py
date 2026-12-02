"""Flask web app for CareMemory interactive demo."""

from __future__ import annotations

import json
import traceback
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context

from carememory.dashboard import create_blueprint as create_dashboard_blueprint
from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig
from carememory.demo_service import InteractiveDemoSession
from carememory.llm_pipeline import LLMPipeline

WEB_ROOT = Path(__file__).resolve().parents[2] / "web"
STATIC_ROOT = WEB_ROOT / "static"


def _sse_pack(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


class _UnavailableClient:
    def complete_json(self, messages, *, max_tokens=None, model=None):
        raise RuntimeError("DeepSeek 客户端不可用")


def create_app(
    *,
    project_root: Path,
    run_id: str | None = None,
    as_of: str | None = None,
    config_path: Path | None = None,
) -> Flask:
    app = Flask(
        __name__,
        static_folder=str(STATIC_ROOT),
        static_url_path="/static",
    )
    session_holder: dict[str, Any] = {"session": None}

    def build_session() -> InteractiveDemoSession:
        config_ok = False
        client: Any = None
        chat_model: Any = None
        review_model: str | None = None
        model_status: dict[str, Any] = {
            "configured": False,
            "reachable": False,
            "authenticated": False,
            "error": "DeepSeek configuration is unavailable",
        }
        cfg = config_path or (project_root / "config" / "deepseek.local.toml")
        try:
            config = DeepSeekConfig.load(cfg)
            client = DeepSeekChatClient(config)
            review_model = config.review_model
            model_status = client.probe()
            config_ok = bool(model_status["reachable"] and model_status["authenticated"])
            if config_ok:
                from langchain_openai import ChatOpenAI
                import httpx

                chat_model = ChatOpenAI(
                    api_key=config.api_key,
                    base_url=config.base_url,
                    model=config.model,
                    temperature=0.1,
                    timeout=config.timeout_seconds,
                    http_client=httpx.Client(trust_env=config.trust_env),
                )
            else:
                client = _UnavailableClient()
        except Exception as error:
            model_status["error"] = str(error)
            client = _UnavailableClient()
        pipeline = LLMPipeline(client, review_model=review_model)
        return InteractiveDemoSession(
            project_root=project_root,
            pipeline=pipeline,
            run_id=run_id,
            as_of=as_of,
            config_ok=config_ok,
            chat_model=chat_model,
            review_model=review_model,
            model_status=model_status,
        )

    def session() -> InteractiveDemoSession:
        if session_holder["session"] is None:
            session_holder["session"] = build_session()
        return session_holder["session"]

    app.register_blueprint(
        create_dashboard_blueprint(lambda: session().store.path, demo_url="/"),
        url_prefix="/dashboard",
    )

    @app.get("/")
    def index():
        return send_from_directory(WEB_ROOT, "index.html")

    @app.get("/api/health")
    def health():
        try:
            st = session().status()
            return jsonify({"ok": True, **st})
        except Exception as error:
            return jsonify({"ok": False, "error": str(error)}), 500

    @app.get("/api/status")
    def status():
        return jsonify(session().status())

    @app.get("/api/residents")
    def residents():
        query = request.args.get("q", "")
        filter_key = request.args.get("filter", "all")
        return jsonify({"items": session().list_residents(query=query, filter_key=filter_key)})

    @app.get("/api/residents/<resident_id>")
    def resident_detail(resident_id: str):
        try:
            return jsonify(session().get_resident_detail(resident_id))
        except KeyError as error:
            return jsonify({"error": str(error)}), 404

    @app.get("/api/work-records")
    def work_records():
        return jsonify({"items": session().list_work_records()})

    @app.get("/api/work-records/<observation_id>")
    def work_record_detail(observation_id: str):
        try:
            return jsonify(session().get_work_record(observation_id))
        except KeyError as error:
            return jsonify({"error": str(error)}), 404

    @app.post("/api/notes/preview")
    def preview_note():
        payload = request.get_json(force=True, silent=True) or {}
        note = str(payload.get("note") or "").strip()
        if not note:
            return jsonify({"error": "笔记不能为空"}), 400
        return jsonify(session().preview_mentions(note))

    @app.get("/api/notes/sample")
    def sample_note():
        from carememory.interactive_demo import sample_note_for

        return jsonify({"note": sample_note_for(None)})

    @app.post("/api/notes")
    def submit_note():
        payload = request.get_json(force=True, silent=True) or {}
        note = str(payload.get("note") or "").strip()
        as_of = payload.get("as_of")
        if not note:
            return jsonify({"error": "笔记不能为空"}), 400
        try:
            result = session().submit_note(note, as_of=as_of)
            return jsonify(result)
        except Exception as error:
            traceback.print_exc()
            return jsonify({"error": str(error)}), 500

    @app.get("/api/facts/pending")
    def pending_facts_api():
        return jsonify({"items": session().list_pending_facts()})

    @app.get("/api/follow-ups/today")
    def today_follow_ups_api():
        return jsonify({"items": session().list_today_follow_ups()})

    @app.post("/api/facts/<memory_id>/review")
    def review_fact_api(memory_id: str):
        payload = request.get_json(force=True, silent=True) or {}
        action = str(payload.get("action") or "").strip()
        result = session().review_fact(memory_id, action)
        code = 200 if result.get("ok") else 400
        return jsonify(result), code

    @app.post("/api/agent/runs")
    def start_agent_run_api():
        payload = request.get_json(force=True, silent=True) or {}
        wants_stream = "text/event-stream" in str(request.headers.get("Accept") or "")
        if wants_stream:
            def generate():
                try:
                    for event in session().stream_agent_run(payload):
                        yield _sse_pack(event)
                except Exception as error:
                    traceback.print_exc()
                    yield _sse_pack({"event": "error", "message": str(error)})

            return Response(
                stream_with_context(generate()),
                mimetype="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
            )
        try:
            return jsonify(session().start_agent_run(payload)), 201
        except (KeyError, ValueError) as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            traceback.print_exc()
            return jsonify({"error": str(error)}), 500

    @app.get("/api/agent/runs/<run_id>")
    def get_agent_run_api(run_id: str):
        try:
            return jsonify(session().get_agent_run(run_id))
        except KeyError:
            return jsonify({"error": "Agent run not found"}), 404

    @app.post("/api/agent/runs/<run_id>/decision")
    def resume_agent_run_api(run_id: str):
        payload = request.get_json(force=True, silent=True) or {}
        try:
            return jsonify(session().resume_agent_run(run_id, payload))
        except KeyError:
            return jsonify({"error": "Agent run not found"}), 404
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:
            traceback.print_exc()
            return jsonify({"error": str(error)}), 500

    @app.post("/api/session/finish")
    def finish_session():
        return jsonify(session().finish())

    @app.post("/api/session/reset")
    def reset_session():
        try:
            if session_holder["session"] is not None:
                session_holder["session"].finish()
        except Exception:
            pass
        session_holder["session"] = build_session()
        return jsonify(session_holder["session"].status())

    return app
