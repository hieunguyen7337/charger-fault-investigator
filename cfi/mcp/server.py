"""Registers the tools with the MCP SDK and enforces argument names and answer size."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from cfi.labels import CAUSES
from cfi.mcp.render import clip
from cfi.mcp.tools import Toolbox

DESCRIPTIONS = {
    "fleet_overview": "Returns the case facts (station in question, time window, complaint), the station table with "
                      "session counts, and the vehicle models seen.",
    "uptime_report": "Returns uptime percent and count of down spells per connector. With station_id, also lists that "
                     "station's down spells with message ids, paged by offset.",
    "list_sessions": "Returns one line per charging session or failed attempt: vehicle, start, duration, energy, peak "
                     "power, state of charge, stop reason. Filterable and paged; limit is 1 to 100.",
    "session_detail": "Returns one session: its summary, min/median/max per measure, 12 evenly spaced readings with "
                      "message ids, and status changes and events around it.",
    "telemetry_summary": "Returns one measure for one station as time bins (count, min, mean, max, message id of the "
                         "max) plus overall min/median/max. Filterable by connector, session and time.",
    "compare_with_peers": "Returns one measure or session outcome for every station side by side, optionally grouped "
                          "by connector, vehicle model, hour of day (UTC), or the number of other stations on the same "
                          "site with a session in progress. group_by: none, connector, vehicle_model, hour_of_day or "
                          "neighbours_busy (not for stop_reasons). metric: power_kw, power_requested_kw, voltage_v, "
                          "current_a, soc_pct, module_temp_c, connector_temp_c, ambient_temp_c, humidity_pct, "
                          "sessions, zero_energy_share, energy_kwh, peak_kw, duration_min, soc_gain, stop_reasons.",
    "list_events": "Returns reported component events (component, variable, value, severity, message id), filterable "
                   "and paged, with a count per kind.",
    "search_messages": "Returns raw protocol messages filtered by station, action, payload text, time, or delay between "
                       "the message time and its receipt; or one whole payload by message_id. Paged.",
    "submit_diagnosis": "Records your diagnosis. Accepts exactly one submission and returns only an acknowledgement. "
                        "cause is one of the labels given in your task; confidence is 0 to 1; evidence_message_ids are "
                        "message ids that support it.",
}


class CappedServer(MCPServer):
    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        tool = self._tool_manager.get_tool(name)
        if tool is not None:
            known = tool.parameters.get("properties", {})
            unknown = [key for key in arguments if key not in known]
            if unknown:
                raise ToolError(clip(f"unknown argument(s) {', '.join(unknown)}; {name} takes: "
                                     f"{', '.join(known) or 'none'}", 500))
        try:
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError:
            raise
        except ToolError as exc:
            raise ToolError(clip(str(exc), 800)) from exc.__cause__


def build_server(db_path: Path, out_path: Path, labels: tuple[str, ...] = CAUSES) -> MCPServer:
    box = Toolbox(db_path, out_path, labels)
    server = CappedServer("cfi", log_level="WARNING")
    for name, description in DESCRIPTIONS.items():
        server.add_tool(getattr(box, name), name=name, description=description, structured_output=False)
    return server
