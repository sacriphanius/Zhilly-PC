import json
from krita import Extension, InfoObject, Krita, ManagedColor
from PyQt5.QtCore import QByteArray, QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPolygonF
from PyQt5.QtNetwork import QHostAddress, QTcpServer


def _find_layer(root, name: str):
    target = (name or "").strip().lower()
    if not target:
        return None
    exact = None
    partial = None
    stack = list(root.childNodes())
    while stack:
        node = stack.pop(0)
        nlow = (node.name() or "").lower()
        if nlow == target and exact is None:
            exact = node
            break
        if target in nlow and partial is None:
            partial = node
        stack.extend(node.childNodes())
    return exact or partial


def _collect_layers(root, active_node) -> list[dict]:
    out = []
    stack = [(n, 0) for n in root.childNodes()]
    while stack:
        node, depth = stack.pop(0)
        out.append({
            "name": node.name(),
            "type": node.type(),
            "visible": bool(node.visible()),
            "opacity": int(node.opacity()),
            "blend_mode": node.blendingMode(),
            "active": node == active_node,
            "depth": depth,
        })
        children = node.childNodes()
        for ch in reversed(children):
            stack.insert(0, (ch, depth + 1))
    return out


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
            return {
                "ok": True,
                "message": "Krita Zhilly Bridge aktif",
                "has_document": app.activeDocument() is not None,
            }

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

        if action == "trigger":
            name = req.get("name", "")
            act = app.action(name)
            if act:
                act.trigger()
                return {"ok": True, "message": f"Eylem tetiklendi: {name}"}
            return {"ok": False, "error": f"Eylem bulunamadı: {name}"}

        doc = app.activeDocument()
        if not doc:
            return {"ok": False, "error": "Aktif bir Krita belgesi yok"}

        if action == "get_status":
            win = app.activeWindow()
            view = win.activeView() if win else None
            active_node = doc.activeNode()
            status = {
                "ok": True,
                "document": doc.name(),
                "width": doc.width(),
                "height": doc.height(),
                "active_layer": active_node.name() if active_node else None,
                "layers": _collect_layers(doc.rootNode(), active_node),
            }
            if view:
                fg = view.foregroundColor().colorForCanvas(view.canvas())
                status["brush_size"] = round(float(view.brushSize()), 1)
                status["opacity"] = round(float(view.paintingOpacity()), 2)
                status["foreground_color"] = fg.name()
                preset = view.currentBrushPreset()
                if preset:
                    status["brush_preset"] = preset.name()
            return status

        if action == "list_layers":
            return {"ok": True, "layers": _collect_layers(doc.rootNode(), doc.activeNode())}

        if action == "add_layer":
            name = req.get("name", "Yeni Katman")
            opacity = int(req.get("opacity", 255))
            blend = (req.get("blend_mode") or "").strip()
            node = doc.createNode(name, "paintlayer")
            node.setOpacity(max(0, min(255, opacity)))
            if blend:
                node.setBlendingMode(blend)
            doc.rootNode().addChildNode(node, None)
            doc.setActiveNode(node)
            doc.refreshProjection()
            return {"ok": True, "message": f"Katman eklendi ve seçildi: {name}"}

        if action == "select_layer":
            node = _find_layer(doc.rootNode(), req.get("name", ""))
            if not node:
                return {"ok": False, "error": f"Katman bulunamadı: {req.get('name', '')}"}
            doc.setActiveNode(node)
            doc.refreshProjection()
            return {"ok": True, "message": f"Aktif katman seçildi: {node.name()}"}

        if action == "set_layer_visibility":
            name = req.get("name", "")
            node = _find_layer(doc.rootNode(), name) if name else doc.activeNode()
            if not node:
                return {"ok": False, "error": f"Katman bulunamadı: {name}"}
            visible = bool(req.get("visible", True))
            node.setVisible(visible)
            if "opacity" in req and req["opacity"] is not None:
                node.setOpacity(max(0, min(255, int(req["opacity"]))))
            doc.refreshProjection()
            return {"ok": True, "message": f"Katman güncellendi: {node.name()} (görünür={visible})"}

        if action == "delete_layer":
            name = req.get("name", "")
            node = _find_layer(doc.rootNode(), name) if name else doc.activeNode()
            if not node:
                return {"ok": False, "error": f"Katman bulunamadı: {name}"}
            lname = node.name()
            node.remove()
            doc.refreshProjection()
            return {"ok": True, "message": f"Katman silindi: {lname}"}

        if action == "set_brush":
            win = app.activeWindow()
            view = win.activeView() if win else None
            if not view:
                return {"ok": False, "error": "Aktif Krita görünümü bulunamadı"}
            changed = []
            if req.get("color"):
                qc = QColor(str(req["color"]))
                if not qc.isValid():
                    return {"ok": False, "error": f"Geçersiz renk: {req['color']}"}
                mc = ManagedColor.fromQColor(qc)
                view.setForeGroundColor(mc)
                changed.append(f"renk={qc.name()}")
            if req.get("size") is not None:
                sz = max(1.0, min(1000.0, float(req["size"])))
                view.setBrushSize(sz)
                changed.append(f"boyut={sz}px")
            if req.get("opacity") is not None:
                op = float(req["opacity"])
                if op > 1.0:
                    op = op / 100.0
                op = max(0.0, min(1.0, op))
                view.setPaintingOpacity(op)
                changed.append(f"opaklık={int(op * 100)}%")
            if req.get("preset"):
                q = str(req["preset"]).strip().lower()
                presets = app.resources("preset")
                match = None
                for pname, pres in presets.items():
                    if pname.lower() == q:
                        match = (pname, pres)
                        break
                    if q in pname.lower() and match is None:
                        match = (pname, pres)
                if not match:
                    return {"ok": False, "error": f"Fırça preset'i bulunamadı: {req['preset']}"}
                view.setCurrentBrushPreset(match[1])
                changed.append(f"fırça={match[0]}")
            return {"ok": True, "message": "Fırça güncellendi: " + (", ".join(changed) or "değişiklik yok")}

        if action == "paint_strokes":
            return self._paint_on_layer(doc, req)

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

        if action == "add_reference_image":
            img_path = req.get("path", "")
            ref_img = QImage(img_path)
            if ref_img.isNull():
                return {"ok": False, "error": f"Referans görsel yüklenemedi: {img_path}"}
            max_w = max(40, int(req.get("max_width", 420)))
            if ref_img.width() > max_w:
                ref_img = ref_img.scaledToWidth(max_w, Qt.SmoothTransformation)
            w, h = doc.width(), doc.height()
            lname = req.get("name", "Referans")
            node = doc.createNode(lname, "paintlayer")
            node.setOpacity(max(0, min(255, int(req.get("opacity", 220)))))
            doc.rootNode().addChildNode(node, None)
            canvas_img = QImage(w, h, QImage.Format_ARGB32)
            canvas_img.fill(Qt.transparent)
            p = QPainter(canvas_img)
            p.drawImage(int(req.get("x", 20)), int(req.get("y", 20)), ref_img)
            p.end()
            ptr = canvas_img.bits()
            ptr.setsize(canvas_img.byteCount())
            node.setPixelData(QByteArray(ptr.asstring()), 0, 0, w, h)
            doc.refreshProjection()
            return {"ok": True, "message": f"Referans görsel eklendi: {lname} ({ref_img.width()}x{ref_img.height()})"}

        if action == "apply_filter":
            aliases = {
                "blur": "gaussian blur",
                "gaussian": "gaussian blur",
                "sharpen": "sharpen",
                "desaturate": "desaturate",
                "grayscale": "desaturate",
                "invert": "invert",
            }
            fname = str(req.get("filter_name", "")).strip().lower()
            fname = aliases.get(fname, fname)
            flt = app.filter(fname)
            if not flt:
                return {"ok": False, "error": f"Krita filtresi bulunamadı: {fname}"}
            node = doc.activeNode()
            if not node:
                return {"ok": False, "error": "Aktif katman yok"}
            cfg = flt.configuration()
            for k, v in (req.get("params") or {}).items():
                cfg.setProperty(k, v)
            flt.setConfiguration(cfg)
            flt.apply(node, 0, 0, doc.width(), doc.height())
            doc.refreshProjection()
            return {"ok": True, "message": f"Filtre uygulandı: {fname} -> {node.name()}"}

        if action == "resize_canvas":
            nw = max(16, int(req.get("width", doc.width())))
            nh = max(16, int(req.get("height", doc.height())))
            if req.get("scale"):
                doc.scaleImage(nw, nh, doc.xRes(), doc.yRes(), "Bicubic")
            else:
                doc.resizeImage(0, 0, nw, nh)
            doc.refreshProjection()
            return {"ok": True, "message": f"Tuval boyutu güncellendi: {nw}x{nh}"}

        if action == "animation":
            cmd = str(req.get("command", "")).strip()
            cur = int(doc.currentTime())
            if cmd == "next_frame":
                doc.setCurrentTime(cur + 1)
                return {"ok": True, "message": f"Kare: {cur + 1}"}
            if cmd == "prev_frame":
                nxt = max(0, cur - 1)
                doc.setCurrentTime(nxt)
                return {"ok": True, "message": f"Kare: {nxt}"}
            if cmd == "goto_frame":
                f = max(0, int(req.get("frame", 0)))
                doc.setCurrentTime(f)
                return {"ok": True, "message": f"Kareye gidildi: {f}"}
            if cmd == "enable_layer_animation":
                node = doc.activeNode()
                if not node:
                    return {"ok": False, "error": "Aktif katman yok"}
                node.enableAnimation()
                return {"ok": True, "message": f"Katman animasyonu açıldı: {node.name()}"}
            if cmd == "toggle_onion_skin":
                node = doc.activeNode()
                if node and hasattr(node, "setOnionSkin"):
                    node.setOnionSkin(not node.onionSkin())
                    doc.refreshProjection()
                    return {"ok": True, "message": f"Soğan kabuğu: {'Açık' if node.onionSkin() else 'Kapalı'}"}
                act = app.action("toggle_onion_skin")
                if act:
                    act.trigger()
                    return {"ok": True, "message": "Soğan kabuğu değiştirildi"}
                return {"ok": False, "error": "Soğan kabuğu eylemi bulunamadı"}
            if cmd == "play_pause":
                act = app.action("play_animation")
                if act:
                    act.trigger()
                    return {"ok": True, "message": "Animasyon oynat/duraklat tetiklendi"}
                return {"ok": False, "error": "Animasyon oynatma eylemi bulunamadı"}
            return {"ok": False, "error": f"Bilinmeyen animasyon komutu: {cmd}"}

        return {"ok": False, "error": f"Bilinmeyen eylem: {action}"}

    def _paint_on_layer(self, doc, req):
        w, h = doc.width(), doc.height()
        layer_name = (req.get("layer_name") or "").strip()
        node = _find_layer(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
        if node is None or node.type() != "paintlayer":
            node = doc.createNode(layer_name or "Zhilly Çizim", "paintlayer")
            doc.rootNode().addChildNode(node, None)
            doc.setActiveNode(node)

        raw = node.pixelData(0, 0, w, h)
        img = QImage(raw, w, h, w * 4, QImage.Format_ARGB32)
        if img.isNull():
            img = QImage(w, h, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
        else:
            img = img.copy()

        if req.get("clear"):
            img.fill(Qt.transparent)

        painter = QPainter(img)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        if req.get("background_color"):
            bg = QColor(str(req["background_color"]))
            if bg.isValid():
                painter.fillRect(0, 0, w, h, bg)

        for st in req.get("strokes") or []:
            pts = st.get("points") or []
            if len(pts) < 2:
                continue
            col = QColor(str(st.get("color", "#111111")))
            if "opacity" in st:
                op = float(st["opacity"])
                col.setAlphaF(op / 100.0 if op > 1.0 else max(0.0, min(1.0, op)))
            pen = QPen(col, float(st.get("width", 4.0)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            poly = QPolygonF([QPointF(float(p[0]), float(p[1])) for p in pts])
            painter.drawPolyline(poly)

        for sh in req.get("shapes") or []:
            stype = sh.get("type", "")
            stroke_c = QColor(str(sh.get("stroke", sh.get("color", "#111111"))))
            sw = float(sh.get("width", 3.0))
            painter.setPen(QPen(stroke_c, sw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin) if sw > 0 else Qt.NoPen)
            fill_val = sh.get("fill")
            if fill_val:
                fc = QColor(str(fill_val))
                painter.setBrush(QBrush(fc) if fc.isValid() else Qt.NoBrush)
            else:
                painter.setBrush(Qt.NoBrush)

            if stype == "circle":
                cx, cy, r = float(sh.get("cx", 0)), float(sh.get("cy", 0)), float(sh.get("r", 20))
                painter.drawEllipse(QPointF(cx, cy), r, r)
            elif stype == "ellipse":
                x, y, rw, rh = float(sh.get("x", 0)), float(sh.get("y", 0)), float(sh.get("w", 40)), float(sh.get("h", 40))
                painter.drawEllipse(QRectF(x, y, rw, rh))
            elif stype == "rect":
                x, y, rw, rh = float(sh.get("x", 0)), float(sh.get("y", 0)), float(sh.get("w", 40)), float(sh.get("h", 40))
                painter.drawRect(QRectF(x, y, rw, rh))
            elif stype == "line":
                painter.drawLine(
                    QPointF(float(sh.get("x1", 0)), float(sh.get("y1", 0))),
                    QPointF(float(sh.get("x2", 0)), float(sh.get("y2", 0))),
                )
            elif stype == "polygon":
                pts = sh.get("points") or []
                if len(pts) >= 3:
                    painter.drawPolygon(QPolygonF([QPointF(float(p[0]), float(p[1])) for p in pts]))
            elif stype == "text":
                txt = str(sh.get("text", ""))
                font = QFont(str(sh.get("font", "Sans")), int(sh.get("font_size", 24)))
                painter.setFont(font)
                painter.drawText(QPointF(float(sh.get("x", 20)), float(sh.get("y", 40))), txt)

        painter.end()
        ptr = img.bits()
        ptr.setsize(img.byteCount())
        node.setPixelData(QByteArray(ptr.asstring()), 0, 0, w, h)
        doc.refreshProjection()
        return {"ok": True, "message": f"Katmana çizim uygulandı: {node.name()}"}


Krita.instance().addExtension(ZhillyBridgeExtension(Krita.instance()))
