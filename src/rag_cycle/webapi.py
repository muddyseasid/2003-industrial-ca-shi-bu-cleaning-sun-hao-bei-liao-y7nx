from functools import lru_cache
from pathlib import Path
import os

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .settings import SPEC
from .workbench import Workbench
from .return_register.records import Missing, WriteConflict, export_plan
from .return_register.service import Register


class Preview(BaseModel):
    capacity: int | None = None
    limit: float | None = None


class Issue(Preview):
    fingerprint: str
    expected: str | None = None
    operator: str


@lru_cache(maxsize=1)
def work():
    return Workbench.fixture()


def register():
    location = Path(os.environ.get('APP_STATE', '.state')) / 'receipts.sqlite3'
    return Register(location)


def prepared(capacity=None, limit=None):
    try:
        return work().preview(capacity, limit)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


app = FastAPI(title=SPEC['name'])
assets = Path(__file__).with_name('frontend')
if assets.is_dir():
    app.mount('/static', StaticFiles(directory=assets), name='static')

    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(assets / 'index.html')


@app.get('/healthz')
def health():
    result = work()
    return {'status': 'ready', 'service': SPEC['name'], 'trained': result.audit['training']}


@app.get('/api/profile')
def profile():
    return work().data_profile()


@app.get('/api/model/audit')
def audit():
    return work().audit


@app.get('/api/tickets/{ticket}')
def incident(ticket: str):
    try:
        return work().incident(ticket)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get('/api/plan')
def show_plan(capacity: int | None = None, limit: float | None = None):
    result, fingerprint = prepared(capacity, limit)
    head = register().head()
    return {'plan': result, 'fingerprint': fingerprint, 'active': head.fingerprint if head else None,
            'zones': SPEC['zones'], 'features': SPEC['features']}


@app.get('/api/compare')
def compare_plan(capacity: int | None = None, limit: float | None = None):
    try:
        return work().compare(capacity, limit)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post('/api/plan/issue')
def issue(request: Issue):
    result, _ = prepared(request.capacity, request.limit)
    try:
        receipt, created = register().commit(result, request.fingerprint, request.expected, request.operator)
    except WriteConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {'created': created, 'receipt': receipt.brief()}


@app.get('/api/export')
def export(capacity: int | None = None, limit: float | None = None):
    result, _ = prepared(capacity, limit)
    return Response(export_plan(result), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=shift-plan.csv'})


@app.get('/api/receipts')
def receipts(after: int = Query(0, ge=0), count: int = Query(20, ge=1, le=100)):
    batch = register().history(after, count)
    return {'items': [row.brief() for row in batch], 'after': batch[-1].sequence if batch else after}


@app.get('/api/receipts/{fingerprint}')
def receipt(fingerprint: str):
    try:
        result = register().lookup(fingerprint)
    except Missing as exc:
        raise HTTPException(404, str(exc)) from exc
    return {'receipt': result.brief(), 'plan': result.plan}
