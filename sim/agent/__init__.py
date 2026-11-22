"""채팅 에이전트 패키지: 승인된 출처로만 답하는 상담 준비 도우미 (docs/chat-agent-spec.md).

시뮬레이터 패키지 옆에 있다. `sim/`을 sys.path에 넣은 뒤 `import agent`로 쓴다.
모델 호출은 나중에 만드는 모델 클라이언트 한 곳에서만 한다. 이 패키지의 설정 읽기(settings)와
경로(paths)는 네트워크를 쓰지 않는다.
"""
