# National delegation contribution analysis (R / fixest)
#
# Reads:  data/clean/all_votes_CLEANED.parquet
# Writes: six CSV files to output/national_delegation_influence
#
# Dependencies:
# install.packages(c("arrow", "dplyr", "tidyr", "tibble", "fixest"))
#
# Run from the project root:
#   Rscript analysis/national_delegation_influence.R
#
# Optional command-line arguments:
#   Rscript analysis/national_delegation_influence.R INPUT.parquet OUTPUT_DIR MINIMUM_SUPPORT
#
# The adjusted model is a grouped-binomial logit:
#   defection ~ country indicators + vote fixed effects
# with standard errors clustered by vote.
#
# Country coefficients are associations relative to a reference country,
# not causal effects. Leave-one-delegation-out majority changes are
# counterfactual sensitivity measures, not proof of causation.


required_packages <- c("arrow", "dplyr", "tidyr", "tibble", "fixest", "lubridate")
missing_packages <- required_packages[
  !vapply(required_packages, requireNamespace, logical(1), quietly = TRUE)
]
if (length(missing_packages) > 0) {
  stop(
    "Missing R packages: ", paste(missing_packages, collapse = ", "),
    "\nInstall them with: install.packages(c(",
    paste(sprintf('"%s"', missing_packages), collapse = ", "), "))"
  )
}

suppressPackageStartupMessages({
  library(dplyr)
  library(tidyr)
  library(tibble)
  library(arrow)
  library(lubridate)
})

VOTE <- "id"
MEMBER <- "member_id"
COUNTRY <- "member_country_code"
GROUP <- "member_group_short_label"
GROUP_CODE <- "member_group_code"
POSITION <- "position"
POSITIONS <- c("FOR", "AGAINST", "ABSTENTION")

DEFAULT_INPUT <- file.path("data", "clean", "all_votes_CLEANED.parquet")
DEFAULT_OUTPUT <- file.path("output", "2024-2029_national_delegation_influence")


# Return the unique modal position. Ties and empty rows are NA.
majority_vec <- function(for_count, against_count, abstention_count) {
  maximum <- pmax(for_count, against_count, abstention_count)
  n_at_max <- (for_count == maximum) +
    (against_count == maximum) +
    (abstention_count == maximum)

  result <- rep(NA_character_, length(maximum))
  valid <- maximum > 0 & n_at_max == 1

  result[valid & for_count == maximum] <- "FOR"
  result[valid & against_count == maximum] <- "AGAINST"
  result[valid & abstention_count == maximum] <- "ABSTENTION"
  result
}


# pivot_wider() only creates columns for positions present in the data.
# Ensure all three substantive positions are always available.
ensure_position_columns <- function(x) {
  for (position_name in POSITIONS) {
    if (!position_name %in% names(x)) {
      x[[position_name]] <- 0L
    }
    x[[position_name]][is.na(x[[position_name]])] <- 0L
  }
  x
}


load_data <- function(path) {
  df <- as.data.frame(arrow::read_parquet(path))

# Keep only votes from the 2024-2029 legislative term.
  df <- df %>%
    mutate(
      timestamp = lubridate::ymd_hms(timestamp, tz = "UTC")
    ) %>%
    filter(
      timestamp >= as.POSIXct("2024-07-16", tz = "UTC")
    )

  required <- c(VOTE, MEMBER, COUNTRY, GROUP, GROUP_CODE, POSITION)
  missing <- setdiff(required, names(df))
  if (length(missing) > 0) {
    stop("Missing required columns: ", paste(missing, collapse = ", "))
  }

  n_input <- nrow(df)

  # Retain the three substantive positions.
  df <- df %>% filter(.data[[POSITION]] %in% POSITIONS)
  n_positions <- nrow(df)

  # Exclude NI. Missing group codes are retained here, matching the
  # original Python filtering logic; required identifiers are checked below.
  df <- df %>%
    filter(is.na(.data[[GROUP_CODE]]) | .data[[GROUP_CODE]] != "NI")
  n_ni <- nrow(df)

  df <- df %>%
    filter(
      !is.na(.data[[VOTE]]),
      !is.na(.data[[MEMBER]]),
      !is.na(.data[[COUNTRY]]),
      !is.na(.data[[GROUP]])
    )
  n_ids <- nrow(df)

  duplicate_rows <- duplicated(df[c(VOTE, MEMBER)]) |
    duplicated(df[c(VOTE, MEMBER)], fromLast = TRUE)

  if (any(duplicate_rows)) {
    examples <- unique(df[duplicate_rows, c(VOTE, MEMBER), drop = FALSE])
    examples <- utils::head(examples, 10)
    stop(
      sum(duplicate_rows), " rows belong to duplicate MEP-vote observations. ",
      "Examples: ",
      paste(
        apply(examples, 1, function(z) paste(z, collapse = " / ")),
        collapse = "; "
      )
    )
  }

  group_counts <- df %>%
    count(.data[[VOTE]], .data[[GROUP]], .data[[POSITION]], name = "n") %>%
    pivot_wider(
      names_from = all_of(POSITION),
      values_from = n,
      values_fill = 0
    ) %>%
    ensure_position_columns()

  group_majority <- group_counts %>%
    mutate(
      party.pos = majority_vec(
        .data[["FOR"]],
        .data[["AGAINST"]],
        .data[["ABSTENTION"]]
      )
    ) %>%
    select(all_of(c(VOTE, GROUP)), party.pos)

  df <- df %>%
    left_join(group_majority, by = c(VOTE, GROUP)) %>%
    mutate(
      party_defected = if_else(
        !is.na(party.pos),
        .data[[POSITION]] != party.pos,
        NA
      )
    )

  diagnostics <- tibble(
    diagnostic = c(
      "input_rows",
      "after_substantive_position_filter",
      "after_NI_exclusion",
      "after_missing_identifier_exclusion",
      "final_analysis_rows",
      "classifiable_member_votes",
      "unclassifiable_member_votes"
    ),
    value = c(
      n_input,
      n_positions,
      n_ni,
      n_ids,
      nrow(df),
      sum(!is.na(df$party_defected)),
      sum(is.na(df$party_defected))
    )
  )

  list(data = df, diagnostics = diagnostics)
}


delegation_contribution <- function(df) {
  out <- df %>%
    group_by(.data[[GROUP]], .data[[COUNTRY]]) %>%
    summarise(
      observed_member_votes = n(),
      classifiable_votes = sum(!is.na(party_defected)),
      defections = sum(party_defected, na.rm = TRUE),
      .groups = "drop"
    ) %>%
    mutate(
      defection_rate_pct =
        100 * defections / if_else(classifiable_votes == 0, NA_real_,
                                   as.numeric(classifiable_votes))
    )

  totals <- out %>%
    group_by(.data[[GROUP]]) %>%
    summarise(
      group_classifiable_votes = sum(classifiable_votes),
      group_defections = sum(defections),
      .groups = "drop"
    )

  out <- out %>%
    left_join(totals, by = GROUP) %>%
    mutate(
      share_of_group_defections_pct =
        100 * defections /
          if_else(group_defections == 0, NA_real_, as.numeric(group_defections)),
      classification_coverage_pct =
        100 * classifiable_votes / if_else(
          observed_member_votes == 0, NA_real_,
          as.numeric(observed_member_votes)
        ),
      group_defection_rate_pct =
        100 * group_defections / if_else(
          group_classifiable_votes == 0, NA_real_,
          as.numeric(group_classifiable_votes)
        ),
      expected_defections_at_group_rate =
        classifiable_votes * group_defection_rate_pct / 100,
      excess_defections_vs_group_rate =
        defections - expected_defections_at_group_rate
    )

  classifiable <- df %>%
    filter(!is.na(party_defected)) %>%
    mutate(defected_int = as.integer(party_defected))

  delegation_vote <- classifiable %>%
    group_by(.data[[GROUP]], .data[[VOTE]], .data[[COUNTRY]]) %>%
    summarise(
      vote_delegation_defections = sum(defected_int),
      vote_delegation_classifiable = n(),
      .groups = "drop"
    )

  group_vote <- classifiable %>%
    group_by(.data[[GROUP]], .data[[VOTE]]) %>%
    summarise(
      vote_group_defections = sum(defected_int),
      vote_group_classifiable = n(),
      .groups = "drop"
    ) %>%
    mutate(
      vote_group_defection_rate =
        vote_group_defections / vote_group_classifiable
    )

  adjusted <- delegation_vote %>%
    left_join(
      group_vote %>% select(
        all_of(c(GROUP, VOTE)), vote_group_defection_rate
      ),
      by = c(GROUP, VOTE)
    ) %>%
    mutate(
      expected_defections_vote_adjusted =
        vote_delegation_classifiable * vote_group_defection_rate
    ) %>%
    group_by(.data[[GROUP]], .data[[COUNTRY]]) %>%
    summarise(
      adjusted_expected_defections =
        sum(expected_defections_vote_adjusted),
      adjusted_observed_defections =
        sum(vote_delegation_defections),
      votes_in_adjusted_comparison = n_distinct(.data[[VOTE]]),
      .groups = "drop"
    ) %>%
    mutate(
      adjusted_excess_defections =
        adjusted_observed_defections - adjusted_expected_defections
    )

  out %>%
    left_join(adjusted, by = c(GROUP, COUNTRY)) %>%
    arrange(
      .data[[GROUP]],
      desc(share_of_group_defections_pct)
    )
}


adjusted_effects <- function(df, minimum_votes = 30) {
  d <- df %>%
    filter(!is.na(party_defected)) %>%
    mutate(defected_int = as.integer(party_defected))

  cells <- d %>%
    group_by(.data[[GROUP]], .data[[VOTE]], .data[[COUNTRY]]) %>%
    summarise(
      defections = sum(defected_int),
      trials = n(),
      .groups = "drop"
    )

  group_values <- sort(unique(as.character(cells[[GROUP]])))
  rows <- list()

  for (group_name in group_values) {
    g_all <- cells %>%
      filter(as.character(.data[[GROUP]]) == group_name)

    support <- g_all %>%
      group_by(.data[[COUNTRY]]) %>%
      summarise(classifiable_votes = sum(trials), .groups = "drop")

    countries <- sort(as.character(
      support[[COUNTRY]][support$classifiable_votes >= minimum_votes]
    ))

    g <- g_all %>%
      filter(as.character(.data[[COUNTRY]]) %in% countries)

    if (length(countries) < 2) {
      rows[[length(rows) + 1L]] <- tibble(
        !!GROUP := group_name,
        country = NA_character_,
        reference_country = NA_character_,
        adjusted_log_odds = NA_real_,
        adjusted_odds_ratio = NA_real_,
        ci_lower_odds_ratio = NA_real_,
        ci_upper_odds_ratio = NA_real_,
        p_value = NA_real_,
        classifiable_votes = NA_integer_,
        model_status = "Skipped: fewer than two eligible delegations"
      )
      next
    }

    reference_country <- countries[[1]]

    # A proportion response with trial weights is the grouped-binomial
    # likelihood: each country-vote cell contributes 'trials' observations.
    g <- g %>%
      mutate(
        country = factor(
          as.character(.data[[COUNTRY]]),
          levels = countries
        ),
        vote_fe = factor(as.character(.data[[VOTE]])),
        defection_rate = defections / trials
      )

    message("\nFitting adjusted model: ", group_name)
    message(
      "Aggregated country-vote cells: ",
      format(nrow(g), big.mark = ",")
    )
    message("Eligible countries: ", length(countries))
    message("Distinct votes: ", dplyr::n_distinct(g$vote_fe))

    group_result <- tryCatch({

      # Validate the grouped-binomial inputs before fitting.
      if (any(!is.finite(g$defection_rate)) ||
          any(g$trials <= 0) ||
          any(g$defections < 0) ||
          any(g$defections > g$trials)) {
        stop("Invalid grouped-binomial data for group: ", group_name)
      }

      model <- fixest::feglm(
        defection_rate ~
          fixest::i(country, ref = reference_country) | vote_fe,
        data = g,
        family = binomial(link = "logit"),
        weights = ~trials,
        vcov = ~vote_fe,
        fixef.rm = "perfect_fit",
        glm.iter = 200,
        fixef.iter = 10000,
        nthreads = 1,
        warn = TRUE
      )

      # Diagnostic: inspect the actual coefficient names returned by fixest
    cat("\n--- Coefficient-name diagnostic:", group_name, "---\n")

    all_coef_names <- names(stats::coef(model))

    cat("Total coefficients:", length(all_coef_names), "\n")
    cat("Country-related coefficient names:\n")

    country_coef_names <- grep(
    "country",
    all_coef_names,
    value = TRUE,
    ignore.case = TRUE
    )

    print(country_coef_names)

    cat("First 30 coefficient names:\n")
    print(utils::head(all_coef_names, 30))

      model_summary <- summary(model, vcov = ~vote_fe)
      coefficient_table <- model_summary$coeftable
      coefficient_names <- rownames(coefficient_table)

      message("Model observations used: ", nobs(model))
      message(
        "Country coefficients estimated: ",
        sum(grepl("^fixest::country::", coefficient_names))
      )

      n_clusters <- dplyr::n_distinct(g$vote_fe)
      critical_value <- stats::qt(0.975, df = n_clusters - 1)

      country_rows <- vector("list", length(countries))

      for (i in seq_along(countries)) {
        country_name <- countries[[i]]

        country_support <- support$classifiable_votes[
          as.character(support[[COUNTRY]]) == country_name
        ][[1]]

        if (identical(country_name, reference_country)) {
          country_rows[[i]] <- tibble(
            !!GROUP := group_name,
            country = country_name,
            reference_country = reference_country,
            adjusted_log_odds = 0,
            adjusted_odds_ratio = 1,
            ci_lower_odds_ratio = 1,
            ci_upper_odds_ratio = 1,
            p_value = NA_real_,
            classifiable_votes = as.integer(country_support),
            model_status = "Fitted (reference country)"
          )
          next
        }

        term <- paste0("fixest::country::", country_name)

        if (!term %in% coefficient_names) {
          warning(
            "Country coefficient not estimated for ",
            group_name, " / ", country_name,
            " (possibly collinear or not identified)."
          )

          country_rows[[i]] <- tibble(
            !!GROUP := group_name,
            country = country_name,
            reference_country = reference_country,
            adjusted_log_odds = NA_real_,
            adjusted_odds_ratio = NA_real_,
            ci_lower_odds_ratio = NA_real_,
            ci_upper_odds_ratio = NA_real_,
            p_value = NA_real_,
            classifiable_votes = as.integer(country_support),
            model_status = "Not estimated: coefficient unavailable"
          )
          next
        }

        estimate <- unname(coefficient_table[term, 1])
        std_error <- unname(coefficient_table[term, 2])
        p_value <- unname(coefficient_table[term, 4])

        lower <- estimate - critical_value * std_error
        upper <- estimate + critical_value * std_error

        country_rows[[i]] <- tibble(
          !!GROUP := group_name,
          country = country_name,
          reference_country = reference_country,
          adjusted_log_odds = estimate,
          adjusted_odds_ratio = exp(estimate),
          ci_lower_odds_ratio = exp(lower),
          ci_upper_odds_ratio = exp(upper),
          p_value = p_value,
          classifiable_votes = as.integer(country_support),
          model_status = "Fitted"
        )
      }

      bind_rows(country_rows)

    }, error = function(e) {
      message("\nMODEL FAILURE: ", group_name)
      message("Exception type: ", class(e)[[1]])
      message("Exception details: ", conditionMessage(e))

      tibble(
        !!GROUP := group_name,
        country = NA_character_,
        reference_country = reference_country,
        adjusted_log_odds = NA_real_,
        adjusted_odds_ratio = NA_real_,
        ci_lower_odds_ratio = NA_real_,
        ci_upper_odds_ratio = NA_real_,
        p_value = NA_real_,
        classifiable_votes = NA_integer_,
        model_status = paste0(
          "Failed: ", class(e)[[1]], ": ", conditionMessage(e)
        )
      )
    })

    rows[[length(rows) + 1L]] <- group_result
  }

  if (length(rows) == 0) {
    return(tibble())
  }

  bind_rows(rows)
}

majority_influence <- function(df) {
  total <- df %>%
    count(.data[[GROUP]], .data[[VOTE]], .data[[POSITION]], name = "n") %>%
    pivot_wider(
      names_from = all_of(POSITION),
      values_from = n,
      values_fill = 0
    ) %>%
    ensure_position_columns()

  original_majority <- total %>%
    transmute(
      !!GROUP := .data[[GROUP]],
      !!VOTE := .data[[VOTE]],
      original_majority = majority_vec(
        .data[["FOR"]],
        .data[["AGAINST"]],
        .data[["ABSTENTION"]]
      )
    )

  by_delegation <- df %>%
    count(
      .data[[GROUP]], .data[[VOTE]], .data[[COUNTRY]],
      .data[[POSITION]], name = "n"
    ) %>%
    pivot_wider(
      names_from = all_of(POSITION),
      values_from = n,
      values_fill = 0
    ) %>%
    ensure_position_columns()

  total_for_join <- total %>%
    select(all_of(c(GROUP, VOTE, POSITIONS)))

  x <- by_delegation %>%
    left_join(
      total_for_join,
      by = c(GROUP, VOTE),
      suffix = c("_delegation", "_total")
    ) %>%
    mutate(
      for_remaining = .data[["FOR_total"]] - .data[["FOR_delegation"]],
      against_remaining =
        .data[["AGAINST_total"]] - .data[["AGAINST_delegation"]],
      abstention_remaining =
        .data[["ABSTENTION_total"]] - .data[["ABSTENTION_delegation"]],
      leave_one_out_majority = majority_vec(
        for_remaining, against_remaining, abstention_remaining
      )
    ) %>%
    left_join(original_majority, by = c(GROUP, VOTE)) %>%
    mutate(
      majority_flipped =
        !is.na(original_majority) &
        !is.na(leave_one_out_majority) &
        original_majority != leave_one_out_majority,
      majority_became_undefined =
        !is.na(original_majority) & is.na(leave_one_out_majority),
      assessed =
        !is.na(original_majority) & !is.na(leave_one_out_majority)
    )

  x %>%
    group_by(.data[[GROUP]], .data[[COUNTRY]]) %>%
    summarise(
      votes_with_delegation = n(),
      assessed_votes = sum(assessed),
      majority_flips = sum(majority_flipped),
      majority_became_undefined = sum(majority_became_undefined),
      .groups = "drop"
    ) %>%
    mutate(
      majority_flip_rate_pct =
        100 * majority_flips / if_else(
          assessed_votes == 0, NA_real_, as.numeric(assessed_votes)
        ),
      majority_impact_rate_pct =
        100 * (majority_flips + majority_became_undefined) /
          if_else(
            votes_with_delegation == 0, NA_real_,
            as.numeric(votes_with_delegation)
          )
    ) %>%
    arrange(.data[[GROUP]], desc(majority_flips))
}


make_rankings <- function(contribution, adjusted, influence) {
  result <- contribution %>%
    left_join(influence, by = c(GROUP, COUNTRY))

  if (nrow(adjusted) > 0 && "country" %in% names(adjusted)) {
    adjusted_join <- adjusted %>%
      rename(!!COUNTRY := country)
    result <- result %>%
      left_join(adjusted_join, by = c(GROUP, COUNTRY))
  }

  result <- result %>%
    group_by(.data[[GROUP]]) %>%
    mutate(
      rank_defection_rate = min_rank(desc(defection_rate_pct)),
      rank_share_of_group_defections =
        min_rank(desc(share_of_group_defections_pct)),
      rank_excess_defections =
        min_rank(desc(excess_defections_vs_group_rate)),
      rank_adjusted_excess_defections =
        min_rank(desc(adjusted_excess_defections)),
      rank_majority_flips = min_rank(desc(majority_flips))
    ) %>%
    ungroup()

  if ("adjusted_log_odds" %in% names(result)) {
    result <- result %>%
      group_by(.data[[GROUP]]) %>%
      mutate(
        rank_adjusted_defection_effect =
          min_rank(desc(adjusted_log_odds))
      ) %>%
      ungroup()
  }

  result %>%
    arrange(.data[[GROUP]], rank_share_of_group_defections)
}


main <- function() {
  command_args <- commandArgs(trailingOnly = TRUE)

  input_path <- if (length(command_args) >= 1) {
    command_args[[1]]
  } else {
    DEFAULT_INPUT
  }

  output_dir <- if (length(command_args) >= 2) {
    command_args[[2]]
  } else {
    DEFAULT_OUTPUT
  }

  minimum_model_votes <- if (length(command_args) >= 3) {
    as.integer(command_args[[3]])
  } else {
    30L
  }

  if (is.na(minimum_model_votes) || minimum_model_votes < 1) {
    stop("MINIMUM_SUPPORT must be a positive integer.")
  }

  if (!file.exists(input_path)) {
    stop("Input file not found: ", normalizePath(input_path, mustWork = FALSE))
  }

  dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)

  message("Reading ", input_path)
  loaded <- load_data(input_path)
  df <- loaded$data
  diagnostics <- loaded$diagnostics

  message("Calculating delegation contributions...")
  contribution <- delegation_contribution(df)

  message("Calculating leave-one-delegation-out majority influence...")
  influence <- majority_influence(df)

  message("Fitting vote-adjusted logistic models by political group...")
  adjusted <- adjusted_effects(df, minimum_model_votes)

  rankings <- make_rankings(contribution, adjusted, influence)

  utils::write.csv(
    df, file.path(output_dir, "vote_level_analysis.csv"),
    row.names = FALSE, na = ""
  )
  utils::write.csv(
    contribution, file.path(output_dir, "delegation_contribution.csv"),
    row.names = FALSE, na = ""
  )
  utils::write.csv(
    influence, file.path(output_dir, "delegation_majority_influence.csv"),
    row.names = FALSE, na = ""
  )
  utils::write.csv(
    adjusted, file.path(output_dir, "delegation_adjusted_effects.csv"),
    row.names = FALSE, na = ""
  )
  utils::write.csv(
    rankings, file.path(output_dir, "delegation_rankings.csv"),
    row.names = FALSE, na = ""
  )
  utils::write.csv(
    diagnostics, file.path(output_dir, "analysis_diagnostics.csv"),
    row.names = FALSE, na = ""
  )

  message("\nTop five delegations by share of group defections:")
  top <- rankings %>%
    group_by(.data[[GROUP]]) %>%
    slice_max(
      order_by = share_of_group_defections_pct,
      n = 5,
      with_ties = FALSE,
      na_rm = TRUE
    ) %>%
    ungroup()

  print(
    top %>%
      select(
        all_of(c(
          GROUP, COUNTRY, "defection_rate_pct",
          "share_of_group_defections_pct",
          "excess_defections_vs_group_rate",
          "adjusted_excess_defections", "majority_flips"
        ))
      ),
    n = Inf
  )

  message("\nDiagnostics:")
  print(diagnostics, n = Inf)
  message("\nFiles saved in ", normalizePath(output_dir, mustWork = TRUE))
}

main()
