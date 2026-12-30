use super::*;
#[test]
fn native_timestamp_actions_round_trip_displayed_value() {
    let display = timestamp_to_local("0").unwrap();
    assert_eq!(local_to_timestamp(&display).unwrap(), "0");
    assert_eq!(
        local_to_timestamp("1970-01-01T08:00:00+08:00").unwrap(),
        "0"
    );
    assert!(timestamp_to_local(&i64::MAX.to_string()).is_err());
}
#[test]
fn timestamp_state_keeps_both_direction_results() {
    let mut state = ToolState::default();
    state.select(ToolKind::Timestamp);
    state.input = "0".into();
    let response = state.run(0);
    assert!(state.apply_result(response));
    state.input = state.output.clone();
    let response = state.run(1);
    assert!(state.apply_result(response));
    assert_eq!(state.output, "0");
    assert!(state.has_result());
}
