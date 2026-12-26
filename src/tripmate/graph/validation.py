from datetime import date

from tripmate.state import TravelState


def validate_trip_request(
    state: TravelState,
) -> list[str]:

    errors = []

    decision = state.get(
        "routing_decision"
    )

    if decision is None:
        return [
            "Routing decision is missing."
        ]

    required_agents = (
        decision.required_agents
    )

    destination = state.get(
        "destination"
    )

    # Trip dates
    start_date = state.get(
        "start_date"
    )

    end_date = state.get(
        "end_date"
    )

    if start_date and end_date:
        try:
            parsed_start = date.fromisoformat(str(start_date))
            parsed_end = date.fromisoformat(str(end_date))
            if parsed_end < parsed_start:
                errors.append(
                    "End date must be on or after the start date."
                )
        except ValueError:
            errors.append(
                "Dates must use YYYY-MM-DD format."
            )

    # Travelers
    adults = state.get(
        "adults"
    )

    # -----------------------------------
    # Flight validation
    # -----------------------------------

    if "flight" in required_agents:

        if not state.get(
            "origin_airport"
        ):
            errors.append(
                "Flight search requires a "
                "valid origin airport."
            )

        if not state.get(
            "destination_airport"
        ):
            errors.append(
                "Flight search requires a "
                "valid destination airport."
            )

        if not state.get(
            "start_date"
        ):
            errors.append(
                "Flight search requires a "
                "departure date."
            )

    # -----------------------------------
    # Hotel validation
    # -----------------------------------

    if "hotel" in required_agents:

        # Hotels require a real geographic
        # destination, not only an airport code
        if not destination:
            errors.append(
                "Hotel search requires a destination city."
            )

        if not start_date:
            errors.append(
                "Hotel search requires a check-in date."
            )

        if not end_date:
            errors.append(
                "Hotel search requires a check-out date."
            )

        if adults is None:
            errors.append(
                "Hotel search requires the number of adults."
            )

    # -----------------------------------
    # Weather validation
    # -----------------------------------

    # Weather also requires a real location
    if "weather" in required_agents and not destination:
        errors.append(
            "Weather search requires a destination city."
        )

    # -----------------------------------
    # Places validation
    # -----------------------------------

    # Places search requires a geographic
    # destination, not an airport code
    if "places" in required_agents and not destination:
        errors.append(
            "Places search requires a destination city."
        )

    return errors