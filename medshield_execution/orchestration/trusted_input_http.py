"""Separate trusted input service; never mount this app under the Agent/BFF.
Deployment supplies authenticated session and task binding resolvers.
"""
from typing import Literal
from fastapi import FastAPI,Header,HTTPException,Response
from pydantic import Field
from .models import Strict
from .protected_input import InputBinding

class PrepareInput(Strict):
    task_id:str=Field(min_length=16,max_length=128)
    text:str=Field(min_length=1,max_length=1000)
class FetchInput(Strict):
    task_id:str=Field(min_length=16,max_length=128)
    input_handle:str=Field(min_length=20,max_length=128)
class IngressIdentity(Strict):
    principal:str
    role:Literal['patient','P1','P2']

def create_trusted_input_app(vault,*,authenticate,load_binding,model_id,tokenizer_sha256):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    def trusted(token,task):
        try:
            who=IngressIdentity.model_validate(authenticate(token))
            b=InputBinding.model_validate(load_binding(who,task))
            if b.model_id!=model_id or b.tokenizer_sha256!=tokenizer_sha256 or b.task_id!=task:
                raise ValueError('MODEL_TASK_BINDING')
            return who,b
        except Exception:raise HTTPException(403,'AUTHORIZATION_REQUIRED')
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse
    @app.exception_handler(RequestValidationError)
    async def invalid_request(request,exc):
        # Framework validation errors normally echo rejected input values.
        return JSONResponse({'detail':'INVALID_INPUT_REQUEST'},status_code=422)
    @app.middleware('http')
    async def no_cache(request,call_next):
        response=await call_next(request);response.headers['Cache-Control']='no-store';return response
    @app.exception_handler(Exception)
    async def generic_error(request,exc):
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':'TRUSTED_INPUT_FAILED'},status_code=500)
    @app.post('/v1/inputs')
    def prepare(req:PrepareInput,authorization:str=Header()):
        who,b=trusted(authorization,req.task_id)
        if who.role!='patient' or who.principal!=b.principal:raise HTTPException(403,'PATIENT_REQUIRED')
        try:return vault.prepare(req.text,b,who.principal)
        except ValueError:raise HTTPException(422,'UNSUPPORTED_INPUT')
        except PermissionError:raise HTTPException(403,'AUTHORIZATION_REQUIRED')
    @app.post('/v1/party-input')
    def fetch(req:FetchInput,authorization:str=Header()):
        who,b=trusted(authorization,req.task_id)
        if who.role not in ('P1','P2'):raise HTTPException(403,'PARTY_REQUIRED')
        try:return vault.fetch(req.input_handle,b,authenticated_party=who.role)
        except (ValueError,PermissionError):raise HTTPException(403,'INPUT_UNAVAILABLE')
    return app
