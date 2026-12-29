from dataclasses import dataclass

from querypilot.config import Settings


# Holds informatino about a database
@dataclass(frozen=True)
class DatabaseEnvironment:
    environment_id: str
    host: str
    port: int
    database: str
    schema: str


class UnknownEnvironmentError(ValueError):
    pass


# stores and retrives authorized databse environments
class EnvironmentRegistry:
    # Recieves a list of authorized database environments and converts to dictionary
    def __init__(self, environments: list[DatabaseEnvironment]) -> None:
        self._environments: dict[str, DatabaseEnvironment] = {}
        # literally just iterating through list and inserting each object into hashmap
        # using its environment ID as the key
        for environment in environments:
            if not environment.environment_id.strip():
                raise ValueError("Environment ID must not be blank")
            if environment.environment_id in self._environments:
                raise ValueError(
                    f"Duplicate environment ID: {environment.environment_id}"
                )

            self._environments[environment.environment_id] = environment

    # check if key exists, throw an exception if it doesn't
    def resolve(self, environment_id: str) -> DatabaseEnvironment:
        if environment_id not in self._environments:
            raise UnknownEnvironmentError(f"Unknown environment: {environment_id}")
        return self._environments[environment_id]


# build our actual environment registry, connect settings class to environment registry
def build_environment_registry(settings: Settings) -> EnvironmentRegistry:
    auction = DatabaseEnvironment(
        environment_id="auction",
        host=settings.auction_host,
        port=settings.auction_port,
        database=settings.auction_database,
        schema=settings.auction_schema,
    )

    return EnvironmentRegistry([auction])
