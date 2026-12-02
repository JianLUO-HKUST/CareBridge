"""Flask dashboard that can run standalone or under the demo web app."""

from __future__ import annotations

import html
import json
from collections.abc import Callable
from pathlib import Path

from flask import Blueprint, Flask, abort, jsonify, request, url_for

from carememory.dashboard import queries
from carememory.dashboard.prompt_catalog import list_prompts

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STATIC_DIR = PROJECT_ROOT / "web" / "dashboard" / "static"

NAV_VIEWS = [
    ("overview_page", "概览", "overview"),
    ("clusters_page", "证据簇", "clusters"),
    ("graph_page", "关系图", "graph"),
    ("signals_page", "日信号", "signals"),
    ("prompts_page", "Prompt", "prompts"),
]

DbPathProvider = Callable[[], Path]


def _shell(
    *,
    title: str,
    active: str,
    tables: list[tuple[str, int]],
    current_table: str | None,
    body: str,
    scripts: list[str] | None = None,
    extra_head: str = "",
    demo_url: str | None = None,
) -> str:
    view_links = []
    for endpoint, label, key in NAV_VIEWS:
        cls = ' class="on"' if key == active else ""
        view_links.append(f'<a href="{url_for(f"dashboard.{endpoint}")}"{cls}>{html.escape(label)}</a>')

    table_links = []
    for name, count in tables:
        label = queries.TABLE_ZH.get(name, name)
        cls = ' class="on"' if name == current_table else ""
        table_links.append(
            f'<a href="{url_for("dashboard.show_table", table=name)}"{cls}>{html.escape(label)} <span>{count}</span></a>'
        )

    script_tags = ""
    for src in scripts or []:
        resolved = src if src.startswith(("https://", "http://")) else url_for("dashboard.static", filename=src)
        script_tags += f'<script src="{html.escape(resolved)}"></script>\n'

    common = f'<script src="{url_for("dashboard.static", filename="js/common.js")}"></script>\n'
    css_url = url_for("dashboard.static", filename="css/dashboard.css")
    dashboard_root = url_for("dashboard.overview_page").rstrip("/")
    base_script = f"<script>window.CAREMEMORY_DASHBOARD_BASE={json.dumps(dashboard_root)};</script>"
    site_switcher = ""
    if demo_url:
        site_switcher = f"""
        <nav class="site-switcher" aria-label="界面切换">
          <a href="{html.escape(demo_url)}" target="_blank" rel="noopener">演示界面</a>
          <a href="{url_for('dashboard.overview_page')}" class="active" aria-current="page">数据后台</a>
        </nav>
        """

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,650&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{css_url}">
{base_script}
{extra_head}
</head>
<body>
{site_switcher}
<aside class="sidebar">
  <div class="brand">
    <p class="brand-kicker">CareMemory</p>
    <h1>活库看板</h1>
  </div>
  <nav class="nav-group">
    <p class="nav-label">视图</p>
    {"".join(view_links)}
  </nav>
  <nav class="nav-group nav-tables">
    <p class="nav-label">数据表</p>
    {"".join(table_links)}
  </nav>
</aside>
<main class="main fade-in">
{body}
</main>
{common}{script_tags}
</body>
</html>
"""


def create_blueprint(db_path_provider: DbPathProvider, *, demo_url: str | None = None) -> Blueprint:
    """Create a read-only dashboard backed by the path returned for each request."""
    blueprint = Blueprint(
        "dashboard",
        __name__,
        static_folder=str(STATIC_DIR),
        static_url_path="/static",
    )

    def db_path() -> Path:
        path = Path(db_path_provider())
        if not path.exists():
            abort(503, description="CareMemory database is unavailable")
        return path

    def tables() -> list[tuple[str, int]]:
        with queries.connect(db_path()) as conn:
            return queries.list_tables(conn)

    def render_shell(**kwargs) -> str:
        return _shell(**kwargs, demo_url=demo_url)

    @blueprint.get("/")
    def overview_page():
        body = """
        <header class="page-head">
          <h2>概览</h2>
          <p class="lede">从这里点进长者、证据簇、关系图或日信号，在 GUI 里串起整条记忆链路。</p>
        </header>
        <div id="overview-root" class="stack">
          <p class="muted">加载中…</p>
        </div>
        """
        return render_shell(
            title="概览 · CareMemory 看板",
            active="overview",
            tables=tables(),
            current_table=None,
            body=body,
            scripts=[
                "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js",
                "js/overview.js",
            ],
        )

    @blueprint.get("/clusters")
    def clusters_page():
        body = """
        <header class="page-head">
          <h2>证据簇</h2>
          <p class="lede">Fact / Trend 证据簇的时间链条与关联结论。</p>
        </header>
        <div class="toolbar" id="cluster-toolbar"></div>
        <div class="split">
          <div class="panel list-panel" id="cluster-list"><p class="muted">加载中…</p></div>
          <div class="panel detail-panel" id="cluster-detail"><p class="muted">选择左侧一个证据簇。</p></div>
        </div>
        """
        return render_shell(
            title="证据簇 · CareMemory 看板",
            active="clusters",
            tables=tables(),
            current_table=None,
            body=body,
            scripts=["js/clusters.js"],
        )

    @blueprint.get("/graph")
    def graph_page():
        body = """
        <header class="page-head">
          <h2>关系图</h2>
          <p class="lede">只展示长者、Event、Fact：长者拥有事件与事实，事实连向其证据事件。</p>
        </header>
        <div class="toolbar" id="graph-toolbar"></div>
        <div class="split graph-split">
          <div id="graph-canvas" class="graph-canvas"></div>
          <aside class="panel detail-panel" id="graph-detail"><p class="muted">点击节点查看摘要。</p></aside>
        </div>
        """
        return render_shell(
            title="关系图 · CareMemory 看板",
            active="graph",
            tables=tables(),
            current_table=None,
            body=body,
            extra_head='<script src="https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js"></script>',
            scripts=["js/graph.js"],
        )

    @blueprint.get("/signals")
    def signals_page():
        body = """
        <header class="page-head">
          <h2>日信号</h2>
          <p class="lede">按日汇总 polarity，并查看单日信号明细。</p>
        </header>
        <div class="toolbar" id="signal-toolbar"></div>
        <div class="chart-wrap">
          <canvas id="signal-chart" height="110"></canvas>
        </div>
        <div class="split" style="margin-top:1.25rem">
          <div class="panel list-panel" id="signal-days"><p class="muted">加载中…</p></div>
          <div class="panel detail-panel" id="signal-detail"><p class="muted">选择某一天查看汇总。</p></div>
        </div>
        """
        return render_shell(
            title="日信号 · CareMemory 看板",
            active="signals",
            tables=tables(),
            current_table=None,
            body=body,
            scripts=[
                "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js",
                "js/signals.js",
            ],
        )

    @blueprint.get("/prompts")
    def prompts_page():
        body = """
        <header class="page-head">
          <h2>Prompt 一览</h2>
          <p class="lede">项目内各阶段 LLM system / guidance 全文（只读）。</p>
        </header>
        <div class="split">
          <div class="panel list-panel" id="prompt-list"><p class="muted">加载中…</p></div>
          <div class="panel detail-panel" id="prompt-detail"><p class="muted">选择左侧一条 Prompt。</p></div>
        </div>
        """
        return render_shell(
            title="Prompt · CareMemory 看板",
            active="prompts",
            tables=tables(),
            current_table=None,
            body=body,
            scripts=["js/prompts.js"],
        )

    @blueprint.get("/t/<table>")
    def show_table(table: str):
        rows_meta = tables()
        allowed = {name for name, _ in rows_meta}
        if table not in allowed:
            abort(404)
        q = request.args.get("q", "").strip()
        page = max(int(request.args.get("page", 1)), 1)
        with queries.connect(db_path()) as conn:
            payload = queries.table_page(conn, table, q=q, page=page)

        head = "".join(f"<th>{html.escape(col)}</th>" for col in payload["columns"])
        body_rows = []
        for row in payload["rows"]:
            cells = "".join(
                f"<td>{html.escape('' if row.get(col) is None else str(row.get(col)))}</td>"
                for col in payload["columns"]
            )
            body_rows.append(f"<tr>{cells}</tr>")

        pager = ""
        total = payload["total"]
        page_size = payload["page_size"]
        if total > page_size:
            parts = []
            query = {"q": q} if q else {}
            if page > 1:
                parts.append(f'<a href="{url_for("dashboard.show_table", table=table, page=page - 1, **query)}">上一页</a>')
            if (page - 1) * page_size + page_size < total:
                parts.append(f'<a href="{url_for("dashboard.show_table", table=table, page=page + 1, **query)}">下一页</a>')
            pager = f'<p class="pager">{"".join(parts)}</p>'

        body = f"""
        <header class="page-head">
          <h2>{html.escape(payload['label'])} <code class="table-code">{html.escape(table)}</code></h2>
          <p class="lede">{total} 行 · 第 {page} 页</p>
        </header>
        <form class="search-form" method="get">
          <input type="search" name="q" value="{html.escape(q)}" placeholder="在本表搜索">
          <button type="submit">搜索</button>
        </form>
        {pager}
        <div class="table-wrap">
          <table class="data-table"><thead><tr>{head}</tr></thead><tbody>{"".join(body_rows)}</tbody></table>
        </div>
        {pager}
        """
        return render_shell(
            title=f"{payload['label']} · CareMemory 看板",
            active="",
            tables=rows_meta,
            current_table=table,
            body=body,
        )

    @blueprint.get("/api/overview")
    def api_overview():
        with queries.connect(db_path()) as conn:
            return jsonify(queries.overview(conn))

    @blueprint.get("/api/clusters")
    def api_clusters():
        kind = request.args.get("kind", "fact")
        resident_id = request.args.get("resident_id") or None
        with queries.connect(db_path()) as conn:
            return jsonify(
                {
                    "kind": kind,
                    "clusters": queries.list_clusters(conn, kind=kind, resident_id=resident_id),
                    "residents": queries.residents_brief(conn),
                }
            )

    @blueprint.get("/api/cluster/<kind>/<cluster_id>")
    def api_cluster_detail(kind: str, cluster_id: str):
        with queries.connect(db_path()) as conn:
            detail = queries.cluster_detail(conn, kind, cluster_id)
        if not detail:
            abort(404)
        return jsonify(detail)

    @blueprint.get("/api/graph")
    def api_graph():
        resident_id = request.args.get("resident_id")
        with queries.connect(db_path()) as conn:
            residents = queries.residents_brief(conn)
            if not resident_id and residents:
                resident_id = residents[0]["resident_id"]
            if not resident_id:
                return jsonify({"nodes": [], "edges": [], "resident": None, "residents": []})
            payload = queries.graph_for_resident(conn, resident_id)
            payload["residents"] = residents
            return jsonify(payload)

    @blueprint.get("/api/signals")
    def api_signals():
        with queries.connect(db_path()) as conn:
            return jsonify(
                queries.signals_series(
                    conn,
                    resident_id=request.args.get("resident_id") or None,
                    date_from=request.args.get("from") or None,
                    date_to=request.args.get("to") or None,
                )
            )

    @blueprint.get("/api/prompts")
    def api_prompts():
        return jsonify({"prompts": list_prompts()})

    @blueprint.get("/api/residents")
    def api_residents():
        with queries.connect(db_path()) as conn:
            return jsonify({"residents": queries.residents_brief(conn)})

    return blueprint


def create_app(db_path: Path) -> Flask:
    """Create the original standalone dashboard application."""
    app = Flask(__name__, static_folder=None)
    app.register_blueprint(create_blueprint(lambda: Path(db_path)))
    return app
