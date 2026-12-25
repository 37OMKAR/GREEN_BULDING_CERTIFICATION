"""Numbers that are not finite (NaN, Infinity, 1e400) or are absurdly large never get in, and an old bad row never breaks a page.

Three layers: request bodies are parsed strictly (StrictRoute) and request models are checked again after coercion (StrictModel, so the
text "NaN" is refused too); database writes refuse NaN/Infinity (models.Num and the JSON serializer); responses turn any non-finite
number that is still around (a row written before these checks) into null.
"""
import json, math
import pydantic
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

MAX_ABS = 1e15   # no quantity on this platform is larger; keeping inputs below it also keeps their sums and products finite


class NonFinite(ValueError): pass


def ok(v):
    """True for a finite number of believable size."""
    try: return math.isfinite(v) and -MAX_ABS <= v <= MAX_ABS
    except (TypeError, OverflowError): return False


def bad_number(v):
    """True when v, or anything inside its dicts and lists, is a number that is not ok()."""
    if isinstance(v, (int, float)): return not ok(v)
    if isinstance(v, dict): return any(bad_number(x) for x in v.values())
    if isinstance(v, (list, tuple)): return any(bad_number(x) for x in v)
    return False


def _checked(kind):
    def parse(text):
        v = kind(text)
        if not ok(v): raise NonFinite(text[:40])
        return v
    return parse

def _constant(text): raise NonFinite(text)


def loads(text):
    """json.loads that refuses NaN, Infinity and numbers too large to be real."""
    try: return json.loads(text, parse_float=_checked(float), parse_int=_checked(int), parse_constant=_constant)
    except NonFinite as e: raise json.JSONDecodeError(f"number {e} is not finite or is larger than 1e15", "", 0)


def dumps(o):
    """Serializer for JSON database columns: a NaN or Infinity is never written."""
    try: return json.dumps(o, allow_nan=False)
    except ValueError as e: raise NonFinite(str(e))


def scrub(o):
    if isinstance(o, float): return o if math.isfinite(o) else None
    if isinstance(o, dict): return {k: scrub(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [scrub(v) for v in o]
    return o


class SafeJSONResponse(JSONResponse):
    def render(self, content):
        try: return super().render(content)
        except ValueError: return super().render(scrub(content))


class StrictModel(pydantic.BaseModel):
    @pydantic.model_validator(mode="after")
    def _finite_numbers(self):
        for k, v in self.__dict__.items():
            if bad_number(v): raise ValueError(f"{k} must be a finite number no larger than 1e15")
        return self


class _StrictRequest(Request):
    async def json(self):
        if not hasattr(self, "_json"): self._json = loads(await self.body())
        return self._json


class StrictRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def strict(request): return await handler(_StrictRequest(request.scope, request.receive))
        return strict
