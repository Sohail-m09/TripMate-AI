import asyncio
import logging

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from tripmate.api.rate_limit import (
    PLAN_TIMEOUT_SECONDS,
    plan_slot,
)
from tripmate.api.schemas import (
    AgentResultResponse,
    SavedTripResponse,
    TripHistoryResponse,
    TripPlanRequest,
    TripPlanResponse,
)
from tripmate.api.security import get_current_user
from tripmate.database.trip_history import (
    get_saved_trip,
    get_trip_history,
)
from tripmate.graph.builder import (
    compile_travel_graph,
)
from tripmate.guards import GuardBlocked, guard_user_query

router = APIRouter(
    prefix="/trips",
    tags=["Trips"],
)

logger = logging.getLogger(__name__)
travel_graph = compile_travel_graph()


@router.post(
    "/plan",
    response_model=TripPlanResponse,
)
async def plan_trip(
    request: TripPlanRequest,
    current_user: dict = Depends(get_current_user),
) -> TripPlanResponse:

    try:
        safe_query = guard_user_query(request.user_query)
    except GuardBlocked as exc:
        raise HTTPException(
            status_code=400,
            detail=exc.message,
        ) from exc

    initial_state = {
        "user_id": current_user["id"],
        "user_query": safe_query,
        "completed_agents": [],
        "failed_agents": [],
    }

    with plan_slot(current_user["id"]):

        try:

            async with asyncio.timeout(PLAN_TIMEOUT_SECONDS):

                result = await travel_graph.ainvoke(
                    initial_state
                )

        except TimeoutError as exc:

            logger.warning("Trip planning timed out")

            raise HTTPException(
                status_code=504,
                detail=(
                    "Trip planning took too long. "
                    "Please try again."
                ),
            ) from exc

        except Exception as exc:

            logger.exception("Trip planning workflow failed")

            raise HTTPException(
                status_code=500,
                detail="Trip planning failed. Please try again.",
            ) from exc

    # -----------------------------------
    # Extract routing information
    # -----------------------------------

    routing_decision = result.get(
        "routing_decision"
    )

    flight_result = result.get(
        "flight_result"
    )

    hotel_result = result.get(
        "hotel_result"
    )

    weather_result = result.get(
        "weather_result"
    )

    places_result = result.get(
        "places_result"
    )

    required_agents = []

    if routing_decision is not None:

        required_agents = (
            routing_decision.required_agents
        )

    # -----------------------------------
    # Build clean API response
    # -----------------------------------

    return TripPlanResponse(

        final_response=result.get(
            "final_response"
        ),

        itinerary=result.get(
            "itinerary"
        ),

        flight_result=(
            AgentResultResponse(
                answer=flight_result.answer,
                tools_used=flight_result.tools_used,
                is_complete=flight_result.is_complete,
            )
            if flight_result
            else None
        ),

        hotel_result=(
            AgentResultResponse(
                answer=hotel_result.answer,
                tools_used=hotel_result.tools_used,
                is_complete=hotel_result.is_complete,
            )
            if hotel_result
            else None
        ),

        weather_result=(
            AgentResultResponse(
                answer=weather_result.answer,
                tools_used=weather_result.tools_used,
                is_complete=weather_result.is_complete,
            )
            if weather_result
            else None
        ),

        places_result=(
            AgentResultResponse(
                answer=places_result.answer,
                tools_used=places_result.tools_used,
                is_complete=places_result.is_complete,
            )
            if places_result
            else None
        ),

        required_agents=required_agents,

        completed_agents=result.get(
            "completed_agents",
            [],
        ),

        failed_agents=result.get(
            "failed_agents",
            [],
        ),

        memory_loaded=result.get(
            "memory_loaded",
            False,
        ),

        trip_saved=result.get(
            "trip_saved",
            False,
        ),

        saved_trip_id=result.get(
            "saved_trip_id"
        ),
    )

@router.get(
    "/history",
    response_model=TripHistoryResponse,
)
async def trip_history(
    current_user: dict = Depends(get_current_user),
) -> TripHistoryResponse:

    user_id = current_user["id"]

    try:

        trips = await get_trip_history(
            user_id=user_id
        )

    except Exception as exc:

        logger.exception("Failed to retrieve trip history")

        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve trip history.",
        ) from exc

    return TripHistoryResponse(
        user_id=user_id,
        total_trips=len(trips),
        trips=trips,
    )


@router.get(
    "/{trip_id}",
    response_model=SavedTripResponse,
)
async def saved_trip(
    trip_id: int,
    current_user: dict = Depends(get_current_user),
) -> SavedTripResponse:

    if trip_id <= 0:
        raise HTTPException(
            status_code=400,
            detail="trip_id must be greater than 0.",
        )

    try:

        trip = await get_saved_trip(
            trip_id=trip_id,
            user_id=current_user["id"],
        )

    except Exception as exc:

        logger.exception("Failed to retrieve saved trip")

        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve saved trip.",
        ) from exc

    if trip is None:
        raise HTTPException(
            status_code=404,
            detail="Trip not found.",
        )

    return SavedTripResponse(
        **trip
    )