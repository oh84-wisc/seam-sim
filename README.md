# 심심 (Seam-Sim) · 성형 정보 도우미

A Korean-first information agent about cosmetic procedures: a labeled face-illustration simulator, with sourced Q&A, refusal and handoff around it.

## The name

- **Seam** has two meanings: the stitch line of a procedure, and the 이음선 (seam) between the original face and the illustration that you drag in 나눠 보기.
- **Sim** is the simulator.

The name is always written with its subtitle, 성형 정보 도우미.

## What it is, and is not

A solo course project, shown on the owner's own machine. It is not a deployed service and it is not medical advice: answers are reference information from approved sources, and every generated image is an AI-generated illustration, not a prediction.

## Running the tests

```sh
uv venv --python 3.12 && uv pip sync --require-hashes sim/requirements.lock
.venv/bin/python -W ignore -m unittest discover -s sim/tests
```

The web app builds with:

```sh
cd web && npm run build
```

Design decisions are recorded in `docs/adr/`.
