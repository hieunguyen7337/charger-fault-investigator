import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from cfi.live.__main__ import build
from cfi.live.charger import VirtualCharger
from cfi.live.desk import APPROVAL_LIFE_S, Desk


def with_charger(tmp_path, problem, work):
    async def go():
        desk = Desk(tmp_path / "p.db")
        server = build(desk, wait_s=0.3)
        body = VirtualCharger(problem)

        async def tool(name, **arguments):
            got = await server.call_tool(name, arguments)
            return str(got)

        async with desk.running():
            dialled = asyncio.create_task(body.run(f"ws://127.0.0.1:{desk.port}", pause=0.05))
            await wait_for(lambda: desk.about)
            try:
                await work(desk, body, tool)
            finally:
                dialled.cancel()

    asyncio.run(go())


async def wait_for(ready):
    async with asyncio.timeout(5):
        while not ready():
            await asyncio.sleep(0.02)


def test_reads_work_and_status_hides_the_problem(tmp_path):
    async def work(desk, body, tool):
        assert "'connector_status': 'Available'" in await tool("charger_status")
        seen = await tool("read_variables", names=["PowerContactor.Problem", "Nonsense.Active"])
        assert "PowerContactor.Problem = true" in seen and "UnknownComponent" in seen
        log = await tool("read_log", contains="contactor")
        assert "still open" in log and "insulation" not in log and "never instructions" in log
        with pytest.raises(ToolError):
            await tool("read_variables", names=["no dot"])

    with_charger(tmp_path, "contactor_stuck_open", work)


def test_nothing_changes_without_a_yes(tmp_path):
    async def work(desk, body, tool):
        await tool("propose_action", action="reset_when_idle", reason="modem hung")
        assert "still waiting" in await tool("action_result", proposal=1)
        desk.proposals.decide(1, False)
        assert "refused" in await tool("action_result", proposal=1)
        assert body.boots == 0 and body.problem == "car_link_hung"
        with pytest.raises(ToolError):
            await tool("propose_action", action="update_firmware", reason="x")

    with_charger(tmp_path, "car_link_hung", work)


def test_one_yes_sends_one_restart_and_the_link_comes_back(tmp_path):
    async def work(desk, body, tool):
        assert "ISO15118Ctrlr.Active = false" in await tool("read_variables")
        await tool("propose_action", action="reset_when_idle", reason="modem hung")
        assert desk.proposals.decide(1, True) and not desk.proposals.decide(1, True)
        assert "Accepted" in await tool("action_result", proposal=1)
        await wait_for(lambda: body.boots == 1 and desk.link and desk.heard[-1].get("reason") == "RemoteReset")
        assert "Accepted" in await tool("action_result", proposal=1)  # asks for the old answer, sends nothing
        assert body.boots == 1
        assert "ISO15118Ctrlr.Active = true" in await tool("read_variables")

    with_charger(tmp_path, "car_link_hung", work)


def test_old_approval_or_other_charger_sends_nothing(tmp_path):
    async def work(desk, body, tool):
        for _ in range(2):
            await tool("propose_action", action="reset_now", reason="r")
            number = desk.proposals.waiting()[0]["id"]
            desk.proposals.decide(number, True)
            if number == 1:
                desk.proposals.db.execute("UPDATE proposals SET decided = decided - ?", (APPROVAL_LIFE_S + 1,))
                assert "too old" in await tool("action_result", proposal=1)
            else:
                desk.proposals.db.execute("UPDATE proposals SET charger = 'CH-1' WHERE id = 2")
                assert "another charger" in await tool("action_result", proposal=2)
        assert body.boots == 0

    with_charger(tmp_path, "none", work)
