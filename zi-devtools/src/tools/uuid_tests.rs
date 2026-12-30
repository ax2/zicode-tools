use super::*;
#[test]
fn uuid_native_state_uses_the_shared_generator() {
    let mut state = ToolState::default();
    state.select(ToolKind::Uuid);
    let response = state.run(0);
    assert!(state.apply_result(response));
    assert_eq!(
        uuid::Uuid::parse_str(&state.output)
            .unwrap()
            .get_version_num(),
        4
    );
    assert!(state.has_result());
    let value = generate_uuid();
    assert_eq!(uuid::Uuid::parse_str(&value).unwrap().get_version_num(), 4);
}
