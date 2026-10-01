from sclera.app import App


def test_heartbeat_disabled_does_not_start_a_task():
    app = App("id", "secret", heartbeat=False)
    assert app._heartbeat_task is None
    app.close()
    assert app._heartbeat_task is None


def test_heartbeat_without_running_loop_defers_until_async():
    app = App("id", "secret")
    assert app._heartbeat_task is None
    app.close()
