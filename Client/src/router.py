import state
import handlers



def route(msg_type, payload): # maami advaith communication protocol: {'type': type, 'payload':<contents dictionary>}
    # registration
    if msg_type == "register_result":
        if payload.get("message") == "ok":
            state.current_user = state.pendingUsername
            state.pendingUsername = None
            state.current_state = state.ClientState.IDLE
            state.ui_events.put({"type": "registration_result", "payload": {"message": "ok", "username": state.current_user}})
        else:
            handlers.show_registration_error("Username already taken. try another.")

    elif msg_type == "user_list":
        if state.current_state == state.ClientState.IDLE:
            state.ui_events.put({"type": "user_list", "payload": payload})

    elif msg_type == "chatrequest":
        if state.current_state == state.ClientState.IDLE:
            handlers.handle_chat_request(payload)
    
    elif msg_type == "chatrequest_result":
        if state.current_state == state.ClientState.IDLE:
            handlers.handle_chat_request_result(payload)
    
    elif msg_type == "chat_started":
        # transition to CHATTING and set up chat interface
        state.current_state = state.ClientState.CHATTING
        state.chat_partner = payload.get("with")
        state.ui_events.put({"type": "chat_started", "payload": payload})

    elif msg_type == "chat":
        if state.current_state == state.ClientState.CHATTING:
            state.ui_events.put({"type": "chat_message", "payload": payload})
    
    elif msg_type == "chat_ended":
        if state.current_state == state.ClientState.CHATTING:
            partner = state.chat_partner
            state.current_state = state.ClientState.IDLE
            state.chat_partner = None
            # Reset showingList so next user_list broadcast shows list properly
            state.ui_events.put({"type": "chat_ended", "payload": {"partner": partner, "message": payload.get("message", "")}})
