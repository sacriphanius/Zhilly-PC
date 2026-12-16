import json
from krita import Extension, InfoObject, Krita
from PyQt5.QtCore import QByteArray
from PyQt5.QtNetwork import QHostAddress, QTcpServer


class ZhillyBridgeExtension(Extension):
    def __init__(self, parent):
        super().__init__(parent)
        self._server = None

    def setup(self):
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._on_connection)
        self._server.listen(QHostAddress.LocalHost, 47892)

    def createActions(self, window):
        pass

    def _on_connection(self):
        sock = self._server.nextPendingConnection()
        if not sock:
            return
        sock.readyRead.connect(lambda: self._handle_read(sock))

    def _handle_read(self, sock):
        raw = bytes(sock.readAll()).decode("utf-8", errors="replace").strip()
        if not raw:
            return
        try:
            req = json.loads(raw)
            res = self._dispatch(req)
        except Exception as exc:
            res = {"ok": False, "error": str(exc)}
        sock.write(QByteArray((json.dumps(res, ensure_ascii=False) + "\n").encode("utf-8")))
        sock.flush()
        sock.disconnectFromHost()

    def _dispatch(self, req):
        app = Krita.instance()
        action = req.get("action")

        if action == "ping":
            return {"ok": True, "message": "Krita Zhilly Bridge aktif"}

        if action == "new_document":
            w = int(req.get("width", 1920))
            h = int(req.get("height", 1080))
            name = req.get("name", "ZhillyCanvas")
            doc = app.createDocument(w, h, name, "RGBA", "U8", "", 300.0)
            win = app.activeWindow()
            if win and doc:
                win.addView(doc)
                return {"ok": True, "message": f"Tuval açıldı: {w}x{h} ({name})"}
            return {"ok": False, "error": "Krita penceresi bulunamadı"}

        doc = app.activeDocument()
        if not doc:
            return {"ok": False, "error": "Aktif bir Krita belgesi yok"}

        if action == "add_layer":
            name = req.get("name", "Yeni Katman")
            opacity = int(req.get("opacity", 255))
            node = doc.createNode(name, "paintlayer")
            node.setOpacity(max(0, min(255, opacity)))
            doc.rootNode().addChildNode(node, None)
            doc.refreshProjection()
            return {"ok": True, "message": f"Katman eklendi: {name}"}

        if action == "add_svg":
            svg = req.get("svg", "")
            name = req.get("name", "Vektör Katman")
            vlayer = doc.createVectorLayer(name)
            doc.rootNode().addChildNode(vlayer, None)
            vlayer.addShapesFromSvg(svg)
            doc.refreshProjection()
            return {"ok": True, "message": f"SVG vektör katmanı eklendi: {name}"}

        if action == "export_image":
            out_path = req.get("path", "")
            if not out_path:
                return {"ok": False, "error": "Çıktı yolu boş"}
            ok = doc.exportImage(out_path, InfoObject())
            return {"ok": ok, "message": f"Dışa aktarıldı: {out_path}" if ok else "Dışa aktarma başarısız"}

        if action == "trigger":
            name = req.get("name", "")
            act = app.action(name)
            if act:
                act.trigger()
                return {"ok": True, "message": f"Eylem tetiklendi: {name}"}
            return {"ok": False, "error": f"Eylem bulunamadı: {name}"}

        return {"ok": False, "error": f"Bilinmeyen eylem: {action}"}


Krita.instance().addExtension(ZhillyBridgeExtension(Krita.instance()))
