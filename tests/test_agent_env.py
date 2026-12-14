from cotral_maintenance.explorer.agent import MCP_TOOL_TIMEOUT_S, child_env


def test_agent_clis_wait_for_a_long_tool_call_instead_of_sending_it_again():
    assert child_env()["MCP_TOOL_TIMEOUT"] == str(MCP_TOOL_TIMEOUT_S * 1000)
