from fastapi import APIRouter

from app.api.v1 import elections, organizations, users, voting

api_router = APIRouter()
api_router.include_router(users.router)
api_router.include_router(organizations.router)
api_router.include_router(elections.router)
api_router.include_router(voting.router)
