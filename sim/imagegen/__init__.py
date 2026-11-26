"""얼굴 빌더용 이미지 생성 클라이언트 (OpenAI GPT Image 2.5).

- client.py: ImageClient (generate, edit), 진짜 전송(openai SDK, 늦게 import), 오류 종류.
- usage.py: 이미지 사용량 기록 (<데이터 루트>/builder/image_usage.jsonl)과 상한 USD 20.
- fake.py: 테스트용 가짜 전송 (PIL 로 만든 고정 PNG, 고정 사용량). 네트워크 없음.

openai 는 client.py 안의 진짜 전송을 만들 때만 import 한다.
"""
