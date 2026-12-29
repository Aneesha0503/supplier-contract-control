"""Minimal read-only Source Systems Lab dashboard (Port 8100).

Inspects health, DB connectivity, seed status, record/document counts, API availability,
and scenario manifest metadata across ApexERP, ApexDMS, ApexQMS, and ApexMail.
Strictly read-only — zero forms or manual-entry CRUD interfaces.
"""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse


def _source_targets() -> list[dict[str, str]]:
    return [
        {
            "code": "APEX_ERP",
            "name": "ApexERP",
            "url": os.getenv("APEX_ERP_URL", "http://localhost:8101"),
            "api_key": os.getenv("APEX_ERP_API_KEY", ""),
            "docs_url": os.getenv("APEX_ERP_PUBLIC_URL", "http://localhost:8101") + "/docs",
        },
        {
            "code": "APEX_DMS",
            "name": "ApexDMS",
            "url": os.getenv("APEX_DMS_URL", "http://localhost:8102"),
            "api_key": os.getenv("APEX_DMS_API_KEY", ""),
            "docs_url": os.getenv("APEX_DMS_PUBLIC_URL", "http://localhost:8102") + "/docs",
        },
        {
            "code": "APEX_QMS",
            "name": "ApexQMS",
            "url": os.getenv("APEX_QMS_URL", "http://localhost:8103"),
            "api_key": os.getenv("APEX_QMS_API_KEY", ""),
            "docs_url": os.getenv("APEX_QMS_PUBLIC_URL", "http://localhost:8103") + "/docs",
        },
        {
            "code": "APEX_MAIL",
            "name": "ApexMail",
            "url": os.getenv("APEX_MAIL_URL", "http://localhost:8104"),
            "api_key": os.getenv("APEX_MAIL_API_KEY", ""),
            "docs_url": os.getenv("APEX_MAIL_PUBLIC_URL", "http://localhost:8104") + "/docs",
        },
    ]


def _probe_source(target: dict[str, str], tenant_id: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "sourceSystemCode": target["code"],
        "name": target["name"],
        "baseUrl": target["url"],
        "docsUrl": target["docs_url"],
        "reachable": False,
        "databaseConnected": False,
        "seeded": False,
        "recordCounts": {},
        "error": None,
    }
    try:
        with httpx.Client(timeout=3.0) as client:
            h = client.get(f"{target['url']}/health")
            if h.status_code == 200:
                hj = h.json()
                out["reachable"] = True
                out["databaseConnected"] = bool(hj.get("databaseConnected"))
                out["databaseDialect"] = hj.get("databaseDialect")
            if target["api_key"]:
                m = client.get(
                    f"{target['url']}/api/v1/metadata",
                    headers={"X-API-Key": target["api_key"], "X-Tenant-ID": tenant_id},
                )
                if m.status_code == 200:
                    mj = m.json().get("data", {})
                    out["seeded"] = bool(mj.get("seeded"))
                    out["datasetSeed"] = mj.get("datasetSeed")
                    out["recordCounts"] = mj.get("recordCounts", {})
    except Exception as exc:
        out["error"] = str(exc)
    return out


def create_lab_app() -> FastAPI:
    app = FastAPI(
        title="SCC Source Systems Lab (Read-Only)",
        version="1.0.0",
        description="Internal read-only status & dataset inspection dashboard for ApexERP, ApexDMS, ApexQMS, and ApexMail.",
    )
    dataset_root = Path(os.getenv("DATASET_ROOT", "data/manufacturing_demo")).resolve()
    tenant_id = os.getenv("LAB_TENANT_ID", "org-helios-mfg-001")

    def _load_manifest() -> dict[str, Any]:
        mpath = dataset_root / "scenario_manifest.json"
        if mpath.exists():
            return json.loads(mpath.read_text(encoding="utf-8"))
        return {"scenarios": [], "file_counts_by_format": {}, "total_generated_files": 0}

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "source-systems-lab", "readOnly": True}

    @app.get("/api/v1/lab/status")
    def lab_status():
        manifest = _load_manifest()
        sources = [_probe_source(t, tenant_id) for t in _source_targets()]
        return {
            "readOnly": True,
            "tenantId": tenant_id,
            "sources": sources,
            "dataset": {
                "seed": manifest.get("deterministic_seed"),
                "totalFiles": manifest.get("total_generated_files", 0),
                "fileCountsByFormat": manifest.get("file_counts_by_format", {}),
                "scenarioCount": len(manifest.get("scenarios", [])),
                "scenarios": manifest.get("scenarios", []),
            },
        }

    @app.get("/", response_class=HTMLResponse)
    def lab_dashboard():
        status = lab_status()
        cards = []
        for s in status["sources"]:
            badge = "ONLINE" if s["reachable"] and s["databaseConnected"] else "OFFLINE"
            counts_html = "".join(
                f"<li><strong>{html.escape(k)}:</strong> {html.escape(str(v))}</li>"
                for k, v in s["recordCounts"].items()
            ) or "<li>No metadata loaded</li>"
            cards.append(
                f"<div class='card'><h3>{html.escape(s['name'])} ({html.escape(s['sourceSystemCode'])}) "
                f"<span class='badge {badge.lower()}'>{badge}</span></h3>"
                f"<p>DB Connected: <strong>{s['databaseConnected']}</strong> | Seeded: <strong>{s['seeded']}</strong></p>"
                f"<p><a href='{html.escape(s['docsUrl'])}' target='_blank'>OpenAPI Docs</a></p>"
                f"<ul>{counts_html}</ul></div>"
            )
        scn_rows = "".join(
            f"<tr><td>{html.escape(sc['scenario_id'])}</td><td>{html.escape(sc['category'])}</td>"
            f"<td>{html.escape(sc['title'])}</td><td>{html.escape(sc['supplier_code'])}</td>"
            f"<td>{html.escape(sc['contract_number'])}</td><td>{html.escape(sc.get('po_number') or '-')}</td></tr>"
            for sc in status["dataset"]["scenarios"]
        )
        return (
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>SCC Source Systems Lab</title>"
            "<style>body{font-family:system-ui,sans-serif;background:#f8fafc;color:#0f172a;margin:24px;}"
            ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin:16px 0;}"
            ".card{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:16px;}"
            ".badge{font-size:11px;padding:2px 8px;border-radius:12px;margin-left:6px;}"
            ".online{background:#dcfce7;color:#166534;}.offline{background:#fee2e2;color:#991b1b;}"
            "table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #cbd5e1;}"
            "th,td{padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:left;font-size:13px;}"
            "</style></head><body>"
            "<h1>SCC Source Systems Lab (Read-Only)</h1>"
            f"<p>Tenant: <strong>{html.escape(tenant_id)}</strong> | Seed: <strong>{status['dataset']['seed']}</strong> | "
            f"Generated Files: <strong>{status['dataset']['totalFiles']}</strong> | Scenarios: <strong>{status['dataset']['scenarioCount']}</strong></p>"
            f"<div class='grid'>{''.join(cards)}</div>"
            "<h2>Manufacturing Dataset Scenarios</h2>"
            f"<table><thead><tr><th>ID</th><th>Category</th><th>Title</th><th>Supplier</th><th>Contract</th><th>PO</th></tr></thead><tbody>{scn_rows}</tbody></table>"
            "</body></html>"
        )

    return app


app = create_lab_app()
