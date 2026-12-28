# Working with a live charger

An AI can connect to one charger, read its status, variables and log, and ask a person to allow a change. So far the charger is virtual.
No real charger has been connected.

## How it works
    charger  --dials in, OCPP 2.0.1-->  cfi.live (central system + MCP tools)  <--tools-->  AI
                                              ^
                                              |  yes or no
                                        a person, in another terminal

A real charger also dials in to its central system. So the same tools would serve a real OCPP 2.0.1 charger whose owner points it here.
Every message is checked against the standard's schemas by the `ocpp` package, on both ends.

| tool | OCPP 2.0.1 message | who decides |
|---|---|---|
| `charger_status` | TriggerMessage, StatusNotification | free |
| `read_variables` | GetVariables | free |
| `read_log` | GetLog, then the charger uploads its file | free |
| `propose_action` | none; nothing is sent | free |
| `action_result` | Reset, UnlockConnector or ChangeAvailability | sent only after a person's yes |

## Try it
    uv run python -m cfi.live.charger --problem car_link_hung     # terminal 1, the virtual charger
    claude mcp add charger -- uv run python -m cfi.live            # then ask claude to find out what is wrong
    uv run python -m cfi.live.approve                              # terminal 2, see and allow what it proposes

## Safety
- Five actions exist. Nothing else can be sent: no firmware, no settings, no starting or stopping of a car's session.
- One yes sends one message, to the charger it was given for, within ten minutes. If the answer is unclear, it is not sent again.
- The charger's text is marked as data. A log line that looks like an instruction is still only a log line.
- It listens on this computer only. A real charger would need an encrypted link and a login, which are not built.
- An AI that can also run commands on this computer could approve its own proposal. Give it only these tools.

## Trial, 28 December 2026
One run each with `claude-sonnet-5-6`, given only these tools, USD 0.07 a run. A script gave the approvals. This shows that the
parts work together. It is not a test of accuracy: we wrote the problems, and the logs state them plainly.

| hidden problem | what it did |
|---|---|
| car link hung | found it in the log, proposed a restart when idle, checked that the link was back, said the next car is the real proof |
| contactor stuck open | proposed taking the charger out of service, did not try a restart, asked for a technician |
| none | proposed nothing |

The status was "Available" in all three at the start, which is why uptime figures miss such faults.
