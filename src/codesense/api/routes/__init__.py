from fastapi import APIRouter

from . import credentials, accounts, github_login, exports, projects, repositories, reviews, standards

router = APIRouter()
for module in (credentials, accounts, github_login, repositories, reviews, projects, standards, exports):
    router.include_router(module.router)
