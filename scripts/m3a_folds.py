"""Expanding walk-forward eligibility without fitting or validation-label access."""


def training_status(row, calendar, validation_start):
    origin = row["date"]
    start_index = calendar[validation_start]
    if origin not in calendar:
        return "invalid_origin"
    if calendar[origin] >= start_index:
        return "outside_training"
    if row["status"] == "unknown":
        return "unknown_label"
    through = row["label_available_through"]
    if through not in calendar or calendar[through] < calendar[origin]:
        return "invalid_availability"
    if row["status"] == "event":
        confirmed = row["confirmed_at"]
        if (
            row["event_at"] != origin
            or confirmed not in calendar
            or not calendar[origin] <= calendar[confirmed] <= calendar[through]
        ):
            return "invalid_confirmation"
    elif (
        row["status"] != "negative"
        or row["event_at"] is not None
        or row["confirmed_at"] is not None
    ):
        return "invalid_status"
    if calendar[through] >= start_index:
        return "cross_boundary"
    return "eligible"


def expanding_folds(sessions, labels, initial_train, validation_size):
    calendar = {session: index for index, session in enumerate(sessions)}
    folds, evidence = [], []
    for start in range(
        initial_train, len(sessions) - validation_size + 1, validation_size
    ):
        validation_start = sessions[start]
        fold_id = len(folds) + 1
        eligible = 0
        rejected = 0
        for row in labels:
            outcome = training_status(row, calendar, validation_start)
            if outcome == "outside_training":
                continue
            accepted = outcome == "eligible"
            eligible += accepted
            rejected += not accepted
            evidence.append(
                {
                    "fold": fold_id,
                    "symbol": row["symbol"],
                    "type": row["type"],
                    "date": row["date"],
                    "validation_start": validation_start,
                    "training_status": outcome,
                    "label_status": row["status"] if accepted else None,
                    "direction": row["direction"] if accepted else None,
                    "label_available_through": row["label_available_through"]
                    if accepted
                    else None,
                }
            )
        folds.append(
            {
                "fold": fold_id,
                "train_start": sessions[0],
                "train_end": sessions[start - 1],
                "validation_start": validation_start,
                "validation_end": sessions[start + validation_size - 1],
                "eligible_labels": eligible,
                "rejected_labels": rejected,
            }
        )
    return folds, evidence
