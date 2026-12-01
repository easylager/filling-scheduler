.PHONY: lint test sample

lint:
	cd backend && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src
	cd frontend && npm run lint && npm run typecheck

test:
	cd backend && uv run pytest -m "not slow"
	cd frontend && npm test && npm run typecheck && npm run lint

sample:
	cd backend && uv run python -c "import json; from pathlib import Path; from filling.api.schemas import AssignmentInput; from filling.domain.calendar import week_from_input; from filling.domain.model import schedule_id; from filling.domain.output import to_document; from filling.solver.pipeline import plan_week; data=json.loads(Path('../examples/filling_only_20_product_assignment_input.json').read_text()); week=week_from_input(AssignmentInput.model_validate(data)); solved=plan_week(week); Path('../schedule.json').write_text(json.dumps(to_document(week, solved.slots, schedule_id(week)).model_dump(by_alias=True), indent=2)+'\n')"
