"""
Mission timeline — rendered with vis-timeline (vis.js) instead of Plotly.

Why vis-timeline instead of Plotly:
  • Background eclipse bands are first-class items that never bleed into
    the navigation / zoom bar (a fundamental Plotly limitation with vrects).
  • Arbitrary row grouping: peri + apo share one row; asc + desc share one
    row — different marker symbols, different colours, zero extra y-axis clutter.
  • Native pan / zoom with smooth mouse-wheel and drag interaction, no
    rangeslider overlap issue.

Returns a self-contained HTML string that PlotView.show_html() renders.
"""

import json
from typing import List, Dict, Any, Tuple


# ── Time helpers ─────────────────────────────────────────────────────────────

def _jd_to_ms(jd: float) -> int:
    """Julian date → Unix timestamp in milliseconds (for JS Date)."""
    return int((jd - 2440587.5) * 86400.0 * 1000.0)


# ── Eclipse interval extraction ───────────────────────────────────────────────

def _eclipse_intervals(
    events: List[Dict[str, Any]]
) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int]]]:
    """
    Return (umbra_ms_pairs, penumbra_ms_pairs) from entry/exit events.
    Each pair is (start_ms, end_ms).
    """
    umbra: List[Tuple[int, int]]    = []
    penumbra: List[Tuple[int, int]] = []
    u0 = p0 = None
    for ev in sorted(events, key=lambda e: e.get("epoch_jd", 0)):
        jd = ev.get("epoch_jd")
        if jd is None:
            continue
        ms = _jd_to_ms(jd)
        et = ev["event_type"]
        if et == "Umbra Entry":
            u0 = ms
        elif et == "Umbra Exit" and u0 is not None:
            umbra.append((u0, ms));  u0 = None
        elif et == "Penumbra Entry":
            p0 = ms
        elif et == "Penumbra Exit" and p0 is not None:
            penumbra.append((p0, ms));  p0 = None
    return umbra, penumbra


# ── HTML template ─────────────────────────────────────────────────────────────

_ECLIPSE_EVENT_TYPES = {
    "Umbra Entry", "Umbra Exit",
    "Penumbra Entry", "Penumbra Exit",
    "Eclipse Change",
}

_ACCESS_COLORS = [
    "#4da6ff", "#66ccff", "#88dd88", "#ffdd44",
    "#ff9955", "#ff88cc", "#aaddff", "#ffaa44",
]

# Marker symbol + CSS class per event type
# Types that share a row have the same group id in the data builder below.
_EVENT_STYLE: Dict[str, Dict] = {
    "Ascending Node":  {"sym": "▲", "cls": "asc-node",  "color": "#4da6ff"},
    "Descending Node": {"sym": "▼", "cls": "desc-node", "color": "#7799ff"},
    "Apoapsis":        {"sym": "◆", "cls": "apoapsis",  "color": "#ff9955"},
    "Periapsis":       {"sym": "◇", "cls": "periapsis", "color": "#ffdd44"},
    "Maneuver":        {"sym": "✕", "cls": "maneuver",  "color": "#ff4444"},
}

_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html><head><meta charset="utf-8">
<link href="https://cdn.jsdelivr.net/npm/vis-timeline@7.7.3/styles/vis-timeline-graph2d.min.css"
      rel="stylesheet">
<style>
html,body{margin:0;padding:0;background:BG_COLOR;overflow:hidden;
          font-family:'Segoe UI',sans-serif;}

/* ── Dark theme overrides ─────────────────────────────────────────────── */
.vis-timeline{border:none!important;}
.vis-panel,.vis-left,.vis-right,.vis-top,.vis-bottom,.vis-center{
  background:BG_COLOR!important; border-color:GRID_COLOR!important;}
.vis-labelset .vis-label{
  color:#cccccc; font-size:11px; background:BG_COLOR;
  border-bottom:1px solid GRID_COLOR; padding:0 6px;}
.vis-time-axis .vis-text{color:#777; font-size:10px;}
.vis-time-axis .vis-grid.vis-major{border-color:GRID_COLOR;}
.vis-time-axis .vis-grid.vis-minor{border-color:MING_COLOR;}
.vis-item{border:none!important; font-size:10px;}
.vis-item.vis-selected{border:none!important;
  box-shadow:0 0 5px rgba(255,255,255,.25)!important;}

/* Access window bars */
.vis-item.vis-range{border-radius:3px!important; color:#111;
  font-size:9.5px; font-weight:600; line-height:1.4; padding:1px 4px;}
.vis-item.vis-range .vis-item-overflow{overflow:hidden;}

/* Eclipse background bands — stay inside content area, never in nav bar */
.vis-item.vis-background.umbra   {background:rgba(3,3,16,.80);}
.vis-item.vis-background.penumbra{background:rgba(18,18,52,.48);}

/* Orbital event point markers */
.vis-item.vis-point,.vis-item.vis-dot{background:transparent!important;
  border:none!important;}
.vis-item.vis-dot{border-width:0!important;}
.vis-item.asc-node  .vis-item-content{color:#4da6ff;font-size:13px;}
.vis-item.desc-node .vis-item-content{color:#7799ff;font-size:13px;}
.vis-item.apoapsis  .vis-item-content{color:#ff9955;font-size:13px;}
.vis-item.periapsis .vis-item-content{color:#ffdd44;font-size:13px;}
.vis-item.maneuver  .vis-item-content{color:#ff4444;font-size:15px;font-weight:700;}
.vis-item.other-evt .vis-item-content{color:#aaaaaa;font-size:11px;}

/* Legend */
#legend{position:fixed;bottom:3px;left:8px;right:8px;
  font:10px 'Segoe UI',sans-serif;color:#666;
  display:flex;gap:14px;align-items:center;flex-wrap:wrap;}
.le{display:flex;align-items:center;gap:4px;}
.lb{width:11px;height:9px;border-radius:2px;display:inline-block;}
</style>
</head><body>
<div id="tl"></div>
<div id="legend">
  <span class="le"><span class="lb" style="background:rgba(18,18,52,.7)"></span>Penumbra</span>
  <span class="le"><span class="lb" style="background:rgba(3,3,16,.9)"></span>Umbra</span>
  <span class="le" style="color:#4da6ff">▲&nbsp;Asc.Node</span>
  <span class="le" style="color:#7799ff">▼&nbsp;Desc.Node</span>
  <span class="le" style="color:#ff9955">◆&nbsp;Apoapsis</span>
  <span class="le" style="color:#ffdd44">◇&nbsp;Periapsis</span>
  <span class="le" style="color:#ff4444">✕&nbsp;Maneuver</span>
</div>

<script src="https://cdn.jsdelivr.net/npm/vis-timeline@7.7.3/standalone/umd/vis-timeline-graph2d.min.js">
</script>
<script>
var D=/*DATA*/null;
document.getElementById('tl').style.height=(window.innerHeight-24)+'px';

var items  = new vis.DataSet(D.items);
var groups = new vis.DataSet(D.groups);

var tl = new vis.Timeline(document.getElementById('tl'), items, groups, {
  orientation:     {axis:'top', item:'top'},
  stack:           false,
  showMajorLabels: true,
  showMinorLabels: true,
  zoomMin:         30*1000,
  zoomMax:         90*86400*1000,
  margin:          {item:3, axis:3},
  tooltip:         {followMouse:true, overflowMethod:'cap'},
  selectable:      false,
  moveable:        true,
  zoomable:        true,
  groupOrder:      'order',
});
tl.fit({animation:false});

window.addEventListener('resize',function(){
  document.getElementById('tl').style.height=(window.innerHeight-24)+'px';
  tl.redraw();
});
</script>
</body></html>
"""


# ── Public API ────────────────────────────────────────────────────────────────

def make_timeline_html(
    events: List[Dict[str, Any]],
    access_windows: List[Dict[str, Any]],
    theme: dict,
) -> str:
    """Return a self-contained vis-timeline HTML string."""

    bg      = theme.get("bg_color",   "#0a0a0a")
    plot_bg = theme.get("plot_bg",    "#111111")
    grid    = theme.get("grid_color", "#2a2a2a")
    ming    = "#1a1a1a"

    groups: List[dict] = []
    items:  List[dict] = []
    _id = 0

    def nid() -> int:
        nonlocal _id; _id += 1; return _id

    # ── Groups ──────────────────────────────────────────────────────────
    # Collect which event types are actually present
    present_types = {e["event_type"] for e in events} - _ECLIPSE_EVENT_TYPES

    station_names = sorted({w["gs_name"] for w in access_windows}) if access_windows else []

    order = 1
    for s in station_names:
        groups.append({"id": s, "content": s, "order": order})
        order += 1

    if "Maneuver" in present_types:
        groups.append({
            "id": "maneuver",
            "content": '<span style="color:#ff4444">✕</span> Maneuver',
            "order": order,
        })
        order += 1

    if "Ascending Node" in present_types or "Descending Node" in present_types:
        groups.append({
            "id": "nodes",
            "content": (
                '<span style="color:#4da6ff">▲</span>'
                '<span style="color:#7799ff">▼</span> Nodes'
            ),
            "order": order,
        })
        order += 1

    if "Apoapsis" in present_types or "Periapsis" in present_types:
        groups.append({
            "id": "apse",
            "content": (
                '<span style="color:#ff9955">◆</span>'
                '<span style="color:#ffdd44">◇</span> Apse'
            ),
            "order": order,
        })
        order += 1

    # Any remaining event types get their own row
    grouped_types = {"Maneuver", "Ascending Node", "Descending Node", "Apoapsis", "Periapsis"}
    for etype in sorted(present_types - grouped_types):
        gid = f"evt_{etype.lower().replace(' ', '_')}"
        groups.append({"id": gid, "content": etype, "order": order})
        order += 1

    # ── Eclipse background items ─────────────────────────────────────────
    umbra_ivs, pen_ivs = _eclipse_intervals(events)

    for t0, t1 in pen_ivs:
        items.append({
            "id": nid(), "start": t0, "end": t1,
            "type": "background", "className": "penumbra", "content": "",
        })
    for t0, t1 in umbra_ivs:
        items.append({
            "id": nid(), "start": t0, "end": t1,
            "type": "background", "className": "umbra", "content": "",
        })

    # ── Access window bars ───────────────────────────────────────────────
    for si, station in enumerate(station_names):
        color = _ACCESS_COLORS[si % len(_ACCESS_COLORS)]
        for w in (x for x in access_windows if x["gs_name"] == station):
            dur_min = w.get("duration_sec", 0) / 60.0
            max_el  = w.get("max_elevation_deg", 0)
            label   = f"{dur_min:.1f}&nbsp;min&nbsp;&nbsp;{max_el:.0f}°"
            tip = (
                f"<b>{station}</b><br>"
                f"AOS: {w.get('aos_utc','')}<br>"
                f"LOS: {w.get('los_utc','')}<br>"
                f"Duration: {dur_min:.1f} min<br>"
                f"Max El: {max_el:.1f}°"
                + (f"<br>Max El at: {w['max_el_utc']}" if w.get("max_el_utc") else "")
            )
            items.append({
                "id":      nid(),
                "group":   station,
                "start":   _jd_to_ms(w["aos_jd"]),
                "end":     _jd_to_ms(w["los_jd"]),
                "type":    "range",
                "content": label,
                "style":   f"background:{color};border-color:{color};",
                "title":   tip,
            })

    # ── Orbital event markers ────────────────────────────────────────────
    # Map event type → group id
    _type_to_group = {
        "Ascending Node":  "nodes",
        "Descending Node": "nodes",
        "Apoapsis":        "apse",
        "Periapsis":       "apse",
        "Maneuver":        "maneuver",
    }

    for ev in events:
        etype = ev["event_type"]
        if etype in _ECLIPSE_EVENT_TYPES:
            continue
        jd = ev.get("epoch_jd")
        if jd is None:
            continue

        style_info = _EVENT_STYLE.get(etype)
        sym   = style_info["sym"]   if style_info else "•"
        cls   = style_info["cls"]   if style_info else "other-evt"
        gid   = _type_to_group.get(etype)
        if gid is None:
            gid = f"evt_{etype.lower().replace(' ', '_')}"

        tip = (
            f"<b>{etype}</b><br>"
            f"{ev.get('utc_str','')}<br>"
            f"{ev.get('description','')}"
        )
        items.append({
            "id":        nid(),
            "group":     gid,
            "start":     _jd_to_ms(jd),
            "type":      "point",
            "content":   sym,
            "className": cls,
            "title":     tip,
        })

    # ── Assemble HTML ────────────────────────────────────────────────────
    data_json = json.dumps(
        {"items": items, "groups": groups},
        separators=(",", ":"),
    ).replace("</script>", r"<\/script>")

    html = (
        _HTML_TEMPLATE
        .replace("BG_COLOR",   bg)
        .replace("GRID_COLOR", grid)
        .replace("MING_COLOR", ming)
        .replace("/*DATA*/null", f"/*DATA*/{data_json}")
    )
    return html
