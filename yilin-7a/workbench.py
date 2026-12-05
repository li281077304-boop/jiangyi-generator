"""Offline Unit 1 mode in the original Flash workbench shell."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread, Timer
import time
from uuid import uuid4
import webbrowser
from zipfile import ZipFile, ZIP_DEFLATED

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.serving import make_server
from merge import InputError
from template_sample import sample

SHELL = Path(__file__).resolve().parents[1] / "v1.2-xml-experiment/res/app/webapp"


def create_app(root):
    app = Flask(__name__, static_folder=str(SHELL/"static"),
                template_folder=str(SHELL/"templates"))
    app.config.update(MAX_CONTENT_LENGTH=40*1024*1024, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    jobs = {}
    lock = Lock()
    for manifest in root.glob("*/job.json"):
        try:
            item = json.loads(manifest.read_text(encoding="utf-8"))
            if manifest.parent.name == item["job_id"]:
                jobs[item["job_id"]] = item
        except (ValueError, OSError, KeyError):
            pass

    @app.before_request
    def same_origin():
        if request.path.startswith("/api/") and (
            request.headers.get("Sec-Fetch-Site") == "cross-site"
            or request.headers.get("Origin", request.host_url.rstrip("/")) != request.host_url.rstrip("/")
        ):
            return jsonify(error="只接受本机工作台请求。"), 403

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="素材总大小超过 40 MB。"), 413

    @app.get("/")
    def index():
        return render_template("index.html", yilin_mode=True)

    @app.get("/api/health")
    def health():
        return jsonify(mode="yilin-unit1")

    @app.get("/api/jobs")
    def list_jobs():
        with lock:
            return jsonify(jobs=sorted(jobs.values(), key=lambda x: -x["created_at"]))

    @app.get("/api/jobs/<job_id>")
    def get_job(job_id):
        with lock:
            if job_id not in jobs:
                return jsonify(error="未找到任务。"), 404
            return jsonify(jobs[job_id])

    @app.post("/api/jobs")
    def create_job():
        if request.form.get("template_type", "1v1") != "1v1":
            return jsonify(error="样张阶段只使用校内一对一模板。"), 400
        uploads = request.files.getlist("files")
        if not 1 <= len(uploads) <= 16:
            return jsonify(error="请选择 Unit 1 的 ZIP 或配套 Word。"), 400
        names = [Path(f.filename.replace("\\", "/")).name if f.filename else "" for f in uploads]
        if any(Path(n).suffix.lower() not in {".zip", ".docx"} for n in names):
            return jsonify(error="只接受 ZIP 和 DOCX。"), 400
        with lock:
            if any(j["status"] == "running" for j in jobs.values()):
                return jsonify(error="先等当前任务完成。"), 409
            job_id = uuid4().hex
            jobs[job_id] = dict(job_id=job_id, status="running", total=2, progress=0,
                               created_at=time.time(), filenames=names, has_result=False,
                               stage="正在识别原卷与解析，并写入一对一模板",
                               items=[dict(topic="Unit 1 This is me", teacher="处理中", student="处理中")])
        scratch = TemporaryDirectory(prefix="yilin-source-")
        try:
            copied = []
            for i, (f, name) in enumerate(zip(uploads, names)):
                p = Path(scratch.name) / str(i) / name
                p.parent.mkdir()
                f.save(p)
                copied.append(p)
        except OSError:
            scratch.cleanup()
            with lock:
                jobs.pop(job_id, None)
            return jsonify(error="无法暂存素材。"), 500

        def execute():
            try:
                with scratch, TemporaryDirectory(prefix=".build-", dir=root) as build:
                    staged = Path(build) / job_id
                    sample(copied, staged)
                    with ZipFile(staged / "Unit 1 样张.zip", "w", ZIP_DEFLATED) as z:
                        for p in sorted(staged.glob("*.docx")):
                            z.write(p, p.name)
                    updated = dict(status="done", progress=2, produced=2,
                                   has_result=True, stage="一对一六模块模板 · 两份 Word",
                                   items=[dict(topic="Unit 1 This is me", teacher="完成", student="完成")])
                    with lock:
                        state = {**jobs[job_id], **updated}
                    (staged/"job.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
                    staged.rename(root / job_id)
            except Exception as exc:
                if not isinstance(exc, InputError):
                    app.logger.exception("Unit 1 generation failed")
                updated = dict(status="error", error=str(exc) if isinstance(exc, InputError) else "生成失败，未保存成品。",
                               items=[dict(topic="Unit 1 This is me", teacher="失败", student="失败")])
            with lock:
                jobs[job_id].update(updated)

        Thread(target=execute, daemon=True).start()
        return jsonify(job_id=job_id, total=2), 202

    def result(job_id):
        with lock:
            if not jobs.get(job_id, {}).get("has_result"):
                return None
        return root / job_id

    @app.get("/api/download/<job_id>")
    def download(job_id):
        folder = result(job_id)
        if not folder or not (folder/"Unit 1 样张.zip").is_file():
            return jsonify(error="成品尚未生成或已移走。"), 404
        return send_file(folder / "Unit 1 样张.zip", as_attachment=True)

    @app.get("/api/open/<job_id>")
    def reveal(job_id):
        folder = result(job_id)
        if not folder or not folder.is_dir():
            return jsonify(error="找不到成品目录。"), 404
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])
        elif os.name == "nt":
            os.startfile(str(folder))
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return jsonify(ok=True)

    return app


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--output", type=Path, required=True)
    args.add_argument("--port", type=int, default=5138)
    args.add_argument("--open", action="store_true")
    options = args.parse_args()
    app = create_app(options.output)
    server = make_server("127.0.0.1", options.port, app, threaded=True)
    if options.open:
        Timer(0.2, lambda: webbrowser.open(f"http://127.0.0.1:{options.port}/")).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
