from gateway.stalker_watch_policy import Observation, WatchState, observe


def test_watch_only_notifies_verified_material_change_and_stops():
    state = WatchState("connector-test", "approved-scope")

    def receipt(text, **kw):
        fields = {
            "source": state.source,
            "scope": state.scope,
            "verified": True,
            "material": text,
            **kw,
        }
        return Observation(**fields)

    def consume(current, item, **kw):
        return observe(
            current, item, **{"source_enabled": True, "scope_approved": True, **kw}
        )

    baseline = consume(state, receipt("old-state"))
    assert baseline.status == "baseline" and baseline.notification_key is None
    repeated = consume(baseline.state, receipt("old-state"))
    assert repeated.status == "unchanged"
    for bad in [
        receipt("new-state", verified=False),
        receipt("new-state", scope="unrelated"),
        receipt("new-state", source="outside"),
    ]:
        result = consume(baseline.state, bad)
        assert result.status == "unverified" and result.state == baseline.state
    for denied in [dict(scope_approved=False), dict(source_enabled=False)]:
        result = consume(baseline.state, receipt("new-state"), **denied)
        assert result.status == "denied" and not result.notification_key
    material = consume(baseline.state, receipt("new-state"))
    assert material.status == "changed" and material.notification_key
    assert consume(material.state, receipt("new-state")).notification_key is None
    terminal = consume(material.state, receipt("verified-final", stop_verified=True))
    assert terminal.status == "completed" and terminal.notification_key
    assert consume(terminal.state, receipt("later")).notification_key is None
