"""Keep provider failures actionable after its foreground process exits."""

from types import SimpleNamespace

from coat.connections import Connections, ConnectionState


def finished_connection(output):
    connection = Connections(8766)
    process = SimpleNamespace(stdout=iter(output.splitlines()), poll=lambda: 1)
    connection.process = process
    connection.state = ConnectionState("remote", "connecting")
    connection._watch(process, "https://example.ts.net", 0)
    return connection.describe()


def test_permission_denial_survives_process_exit():
    state = finished_connection("sending serve config: Access denied: serve config denied")
    assert state["status"] == "failed"
    assert "serve config denied" in state["message"]
    assert state["url"] is None


def test_local_operator_requirement_explains_how_to_reconnect():
    state = finished_connection(
        "sending serve config: Access denied: serve config denied\n"
        "Use 'sudo tailscale funnel --https=443 8878'.\n"
        "To not require root, use 'sudo tailscale set --operator=$USER' once.\n"
    )
    assert state["status"] == "setup_required"
    assert 'sudo tailscale set --operator="$USER"' in state["message"]
    assert "reconnect" in state["message"]


def test_a_ready_tunnel_that_exits_is_disconnected():
    state = finished_connection("Available on the internet:")
    assert state["status"] == "disconnected"
    assert state["url"] is None
