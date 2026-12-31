# Orchestrator: 모델·effort

Orchestrator가 아래 상황에서만 읽는 파일이다. 역할과 기본 절차는 [orchestrator.md](orchestrator.md)에 있다.

서브에이전트에 구현을 맡기지 않으므로 워커 모델이 곧 구현 모델이다.

Orchestrator의 기본값은 Claude Fable/medium, Codex Astra/medium이고, 하한은 Claude Opus 또는 Codex Sol이다. 기본값으로 띄울 때 그 도구의 한도가 `HERDR_ORCHESTRATOR_LIMIT_PCT` 이상이면 실행기가 한 단계 아래(Opus/high, Sol/high)로 띄운다. Claude 모델의 사용 한도가 실제로 차면 적어 둔 모델이라도 바로 아래로 바꾼다(Fable → Opus → Sonnet. Orchestrator와 검증은 Opus까지): 떠 있는 세션은 하네스가 그 자리에서 바꾸고 `[모델 전환]`으로 이어 가게 하며, 새 세션과 검증은 한도가 풀릴 때까지 아래 모델로 뜬다. 그래서 워커 화면의 모델이 설정과 달라도 되돌리지 않는다. Orchestrator는 하한보다 아래인 Sonnet·Terra·Luna 등으로는 한도가 부족해도 자동 대체하지 않는다. 기존에 지정된 모델·effort를 유지하고, 쓸 수 있는 허용 모델이 없으면 `[차단]`으로 Commander에 한도·중지 상태와 대안을 보고한다. 실행기는 시작 요청 모델을 검사하지만, 시작 argv만으로 세션 화면에서 실제 적용된 모델을 증명할 수 없다. 자동 재기동 뒤 Commander가 실제 화면의 모델·effort를 확인하고 하한 미달이면 세션을 중지한다.

`.agents/harness.env`의 `HERDR_<역할>_MODEL`·`HERDR_<역할>_EFFORT`에 값이 있으면 사용자가 정한 값이다. 세션을 띄울 때 `--model`과 effort 인자를 적지 않는다. 작업이 어렵거나 동시성·설계 작업이어도 올리지 않는다. 다른 값을 적으면 실행기가 거부한다. 그 값으로 어렵다고 판단되면 Commander에 바꿀 값과 이유를 보내 사용자 결정을 받는다. 사용자가 harness.env를 고친 뒤 새로 띄운 세션부터 그 값을 쓴다. 이미 다른 값으로 떠 있는 세션은 지금 작업의 [완료] 뒤에 끄고 인자 없이 다시 띄운다.

값이 비어 있을 때만 아래 표로 고르고, 고른 이유를 세션 장부에 적는다.

| 작업 | Claude | Codex |
| --- | --- | --- |
| 명세가 정해진 구현·테스트 | `--model sonnet`, medium | 기본 모델, medium |
| 도메인 로직, 동시성, 복잡한 리팩터링 | 기본 표 모델, high | 기본 모델, high |
| 되돌리기 어려운 설계 | 기본 표 모델, xhigh | 기본 모델, xhigh |
