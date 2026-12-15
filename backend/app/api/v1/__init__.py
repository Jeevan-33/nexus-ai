"""Version 1 of the API. A breaking change would go into a new v2 package.

Each router declares its full prefix. FastAPI does not add a parent's prefix to the
route object, so a shared parent prefix would be missing from the logs.
"""

from app.api.v1 import auth, organization

routers = (auth.router, organization.router)
