from typing import Annotated

from fastapi import Depends, Request

from ..broadcast import Broadcaster
from ..service import Service


def get_service(request: Request) -> Service:
    return request.app.state.service


def get_broadcaster(request: Request) -> Broadcaster:
    return request.app.state.broadcaster


ServiceDep = Annotated[Service, Depends(get_service)]
BroadcasterDep = Annotated[Broadcaster, Depends(get_broadcaster)]
