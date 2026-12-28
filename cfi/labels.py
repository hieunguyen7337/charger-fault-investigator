"""The causes an agent may return, and the words no case database may contain."""

CAUSES: tuple[str, ...] = (
    "cooling_degraded",
    "power_module_lost",
    "ccs_comms_intermittent",
    "contactor_not_closing",
    "isolation_monitor_false_trip",
    "connector_temp_sensor_drift",
    "backend_link_flapping",
    "payment_auth_timeout",
    "vehicle_side_limit",
    "site_power_limit",
    "no_fault",
)

LEAK_TERMS: tuple[str, ...] = CAUSES + tuple(c.replace("_", " ") for c in CAUSES) + (
    "cooling", "coolant", "module lost", "module_lost", "powermodule", "intermittent", "contactor",
    "isolation", "insulation", "groundfault", "drift", "flapping", "payment", "timeout", "vehicle_side",
    "site_power", "sitepower", "powerlimit", "power_limit", "nofault", "derat", "pilot", "ccs",
    "comms", "communication", "sensor",
)
