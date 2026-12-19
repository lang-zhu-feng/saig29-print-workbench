"""印刷工作台，仅在本机提供页面和出稿服务。"""
import base64
import io
import json
import re
import sys
import webbrowser
import logging
from logging.handlers import RotatingFileHandler
import zipfile
from http.client import HTTPConnection, HTTPException
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Lock, Thread
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from PIL import Image, UnidentifiedImageError

import deepseek29
from sheet29 import read_sheet
from orders29 import plan,csv_manifest,job_name
from engine import build_print_file, save_output, process_batch, check_ratio, oriented_size, check_ppi

BASE = Path(__file__).resolve().parent
OUT = BASE / "output"
OUT.mkdir(exist_ok=True)
SPECS = BASE / "尺寸表.json"
PORT = 2929
APP_ID = "saig-29-print"
PRINT_LOCK = Lock()

# 仅记录动作、匿名工单短号和结果。日志留在本机，不写请求正文、参数原文、路径或密钥。
LOG = logging.getLogger("saig29.jobs")
LOG.setLevel(logging.INFO)
LOG.propagate = False
if not LOG.handlers:
    handler = RotatingFileHandler(OUT / "出稿日志.log", maxBytes=1024*1024, backupCount=3,
                                  encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
    LOG.addHandler(handler)



class PrintServer(ThreadingHTTPServer):
    # 浏览器可同时预建多个连接，空闲连接不应阻塞后续请求。
    request_queue_size = 32


def generate(data, check_only=False):
    item = str(data.get("id") or "").strip()
    if not re.fullmatch(r"[\w .()-]{1,48}", item) or item.endswith("."):
        raise ValueError("物料编号请用 1 至 48 位中文、字母、数字、空格、短横线、括号或下划线。")
    material = str(data.get("material") or data.get("paper_type") or "").strip()
    if not 1 <= len(material) <= 40:
        raise ValueError("请填写材质，最多 40 个字。")
    try:
        w, h = (float(data[key]) for key in ("w_mm", "h_mm"))
    except (KeyError, ValueError, TypeError):
        raise ValueError("请检查成品宽高和出血是否填写为数字。")
    if not (10 <= w <= 5000 and 10 <= h <= 5000):
        raise ValueError("成品宽高需在 10–5000 mm 之间，出血需在 0–100 mm 之间。")
    source = io.BytesIO(base64.b64decode(data["image"], validate=True))
    try:
        with Image.open(source) as img:
            x, y = oriented_size(img)
    except UnidentifiedImageError:
        raise ValueError("图片无法读取，请检查格式和文件内容。")
    check_ratio(x, y, w, h)
    sp=plan(data,x,y,w,h,material)
    if check_only:
        return {"ok":True,**sp}
    source.seek(0)
    canvas=build_print_file(source,w,h,sp['bleed_mm'],material,item,factor=sp['factor'],stock_data=sp)
    folder=OUT/uuid4().hex
    folder.mkdir()
    stem=folder/job_name(sp)
    save_output(canvas,str(stem))
    sp['edge_ai']=canvas.info['edge_review']
    sp['stroke']=sp['edge_ai']['stroke']
    (folder/'工单.json').write_text(json.dumps(sp,ensure_ascii=False),encoding='utf8')
    LOG.info("出稿成功  工单 %s  %s PPI  %s  裁切线 %s/8",
             folder.name[:8], sp['ppi'], f"AI 放大 {sp['factor']} 倍" if sp['factor']>1 else "保留原图",
             sp['edge_ai']['marks']['count'])
    return {"ok":True,"verified":True,**sp,"pdf":f"{folder.name}/{stem.name}.pdf","png":f"{folder.name}/{stem.name}.png"}


def package(paths):
    if not isinstance(paths, list) or not paths:
        raise ValueError("尚无可打包的 PDF。")
    files = []
    names=set()
    items=[]
    for path in paths:
        file = (OUT / path).resolve()
        if not file.is_relative_to(OUT) or not file.name.endswith("_印刷稿.pdf") or not file.is_file():
            raise ValueError("找不到已生成的印刷文件，请重新生成。")
        ticket=file.parent/'工单.json'
        if not ticket.exists():raise ValueError('请重新生成后打包。')
        sp=json.loads(ticket.read_text('utf8'))
        if sp['filename']!=file.name:raise ValueError('工单与印刷稿不符。')
        if sp.get('edge_ai',{}).get('marks',{}).get('count')!=8:raise ValueError('旧工单缺少裁切线渲染复核，请重新生成。')
        if 'paper_type' not in sp:raise ValueError('旧工单缺少材料规格，请重新出稿。')
        items.append(sp)
        if sp['id'].casefold() in names:
            raise ValueError("压缩包内物料编号重复。")
        names.add(sp['id'].casefold())
        files.append(file)
    dest = OUT / (uuid4().hex + ".zip")
    with zipfile.ZipFile(dest, "w") as archive:
        archive.writestr('印刷交接清单.csv',csv_manifest(items))
        for file in files:
            archive.write(file, arcname=file.name)
    LOG.info("打包完成  %d 份 PDF  1 份交接清单  批次 %s",len(files),dest.stem[:8])
    return {"ok": True, "zip": dest.name}


class Handler(SimpleHTTPRequestHandler):
    timeout = 30

    def log_request(self, code="-", size="-"):
        # 不将每个请求同步写入用户可能暂停的命令行窗口。
        pass

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE), **kwargs)

    def local_request(self):
        host = self.headers.get("Host")
        return host in (f"localhost:{PORT}", f"127.0.0.1:{PORT}") and \
            self.headers.get("Origin", "http://" + host) == "http://" + host

    def end_headers(self):
        self.send_header("X-Frame-Options","DENY")
        self.send_header("X-Content-Type-Options","nosniff")
        super().end_headers()

    def send_head(self):
        # 本地工作台只提供可展示的静态资源。仓库、内部工单和日志不对网页开放。
        path=Path(self.translate_path(self.path)).resolve()
        if (not path.is_relative_to(BASE) or any(p.startswith('.') for p in path.relative_to(BASE).parts)
            or path.name=='工单.json' or path.name.startswith('出稿日志.log') or (path.is_dir() and path!=BASE)):
            self.send_error(404)
            return None
        return super().send_head()

    def do_GET(self):
        if not self.local_request():
            return self.send_error(403)
        if urlsplit(self.path).path == "/api/health":
            return self.reply({"status": "ok", "app": APP_ID, "production29": True, "large_label": True, "line_gap_v2": True, "edge_ai_v1": True, "mark_ai_v1": True, "stock_v1": True, "job_log_v1": True, "parameter_strip": True, "pdf_count": len(list(OUT.glob("*_印刷稿.pdf")))})
        super().do_GET()

    def do_POST(self):
        if not self.local_request() or self.headers.get_content_type() != "application/json":
            return self.send_error(403)
        try:
            length = int(self.headers["Content-Length"])
            is_ai = self.path.startswith("/api/deepseek/")
            if is_ai and (not 0 < length <= 20000 or
                          self.headers.get("Origin") != "http://" + self.headers["Host"]):
                return self.reply({"error":"请通过本机页面提交文字。"},403)
            if self.path=="/api/sheet" and length>6000000:
                return self.reply({"error":"尺寸表不能超过 4 MB。"},400)
            data = json.loads(self.rfile.read(length))
            if not isinstance(data,dict):
                raise ValueError("请求格式无效。")
            if is_ai:
                return self.reply(deepseek29.dispatch(self.path.rsplit("/",1)[-1],data))
            if self.path=="/api/sheet":
                try:
                    rows=read_sheet(base64.b64decode(data["file"],validate=True),data["kind"])
                except ValueError:
                    raise
                except Exception as exc:
                    raise ValueError("表格无法读取，请按模板另存为 CSV。") from exc
                LOG.info("读取尺寸表  %d 项物料",len(rows))
                return self.reply({"ok":True,"items":rows})
            # 大画布占用内存较多，限制同时生成的数量，网页和健康检查仍可用。
            with PRINT_LOCK:
                if self.path in ("/api/one", "/api/check"):
                    result = generate(data, check_only=self.path == "/api/check")
                elif self.path == "/api/batch":
                    items = process_batch(SPECS, BASE / "designs", OUT)
                    result = {"ok": True, "results": [row["id"] for row in items]}
                elif self.path == "/api/package":
                    result = package(data["paths"])
                else:
                    return self.send_error(404)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, Image.DecompressionBombError) as err:
            stage={"/api/check":"预检","/api/one":"出稿","/api/package":"打包","/api/sheet":"读表","/api/batch":"批量出稿"}.get(self.path)
            if stage:
                LOG.warning("%s未通过  %s",stage,"原稿与成品比例不符" if "比例不符" in str(err) else "请在工作台核对提示")
            return self.reply({"error": str(err)}, 400)
        self.reply(result)

    def reply(self, body, status=200):
        payload = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def running_here(port):
    conn = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/api/health")
        response = conn.getresponse()
        info = json.loads(response.read(4096))
        return info if response.status == 200 and info.get('app') == APP_ID else {}
    except (OSError, HTTPException, ValueError, AttributeError):
        return {}
    finally:
        conn.close()


def main():
    global PORT
    # Keep ongoing jobs on older instances intact.
    for port in (2929,2930,2931,2932):
        existing=running_here(port)
        if not existing or existing.get('job_log_v1'):
            PORT=port
            break
    url = f"http://127.0.0.1:{PORT}/"
    if "--settings" in sys.argv:
        url += "#deepseek"
    open_browser = "--open" in sys.argv
    try:
        server = PrintServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if running_here(PORT).get("job_log_v1"):
            print(f"印刷工作台已启动 {url}")
            if open_browser:
                webbrowser.open(url)
            return 0
        print(f"无法启动印刷工作台。请检查本机端口 {PORT} 是否已被其他程序占用。")
        return 1

    with server:
        LOG.info("工作台启动  本机端口 %d",PORT)
        print(f"印刷工作台 {url}   按 Ctrl+C 停止", flush=True)
        if open_browser:
            # 某些默认浏览器会长时间阻塞启动调用，不能让服务器等待它返回。
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
