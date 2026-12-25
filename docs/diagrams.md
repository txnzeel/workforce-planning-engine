# Diagrams

The integrations with HR and a live call system, and the roadmap, are proposed. The data is synthetic.

## System context

```mermaid
flowchart LR
  ACD[(Call system / ACD)] -->|half-hour call history| E((Workforce Planning Engine))
  CAL[Holiday and campaign calendar] -->|events| E
  HR[HR and contracts] -->|shift rules, cost per hour| E
  E -->|roster| WP[Workforce planner]
  E -->|dashboards| OM[Operations manager]
  E -->|cost view| FIN[Finance]
  E -->|star schema| PBI[Power BI]
```

## As-is process

```mermaid
flowchart TB
  a1([Week starts]) --> a2[Planner averages recent weeks] --> a3[Planner adds a flat buffer] --> a4[Planner builds two fixed shifts] --> a5[Manager runs the week] --> a6{Weekly target met?}
  a6 -->|yes| a8([Peaks stay hidden])
  a6 -->|no| a9[Add people everywhere] --> a2

  classDef planner fill:#cce3fd,stroke:#257de0,color:#191919
  classDef engine fill:#ccf1ea,stroke:#00a888,color:#191919
  classDef manager fill:#fde3d5,stroke:#f47230,color:#191919
  class a2,a3,a4 planner
  class a5,a6,a9 manager
```

## To-be process

```mermaid
flowchart TB
  b1([Week starts]) --> b2[Planner loads history and calendar] --> b3{Data checks pass?}
  b3 -->|no| b4[Fix the source] --> b2
  b3 -->|yes| b5[Engine picks a forecast model] --> b6[Engine sets the Erlang A requirement] --> b7[Engine builds staggered shifts] --> b8[Engine simulates 1,000 weeks] --> b9{Manager: risk acceptable?}
  b9 -->|no| b12[Raise the planning target] --> b6
  b9 -->|yes| b10[Publish roster] --> b11[Review by queue, day and half-hour]

  classDef planner fill:#cce3fd,stroke:#257de0,color:#191919
  classDef engine fill:#ccf1ea,stroke:#00a888,color:#191919
  classDef manager fill:#fde3d5,stroke:#f47230,color:#191919
  class b2,b4 planner
  class b5,b6,b7,b8 engine
  class b9,b10,b11,b12 manager
```

## Data flow

```mermaid
flowchart LR
  H[(Call history)] --> P1[1 Validate] --> P2[2 Forecast] --> P3[3 Staff requirement] --> P4[4 Roster] --> P5[5 Risk test] --> P6[6 Report]
  C[(Calendar)] --> P2
  R[(Shift rules)] --> P4
  P2 --> D1[(Forecast)]
  P4 --> D2[(Roster)]
  P5 --> D3[(Risk grid)]
  D1 --> P6
  D2 --> P6
  D3 --> P6
```

## Data model

```mermaid
erDiagram
  DIM_DATE ||--o{ FACT_INTERVAL : date_key
  DIM_QUEUE ||--o{ FACT_INTERVAL : queue_key
  DIM_TIME ||--o{ FACT_INTERVAL : time_key
  DIM_DATE {
    int date_key PK
    date date
    int week
    string weekday
    bool is_weekend
  }
  DIM_QUEUE {
    int queue_key PK
    string queue
    int target_aht_s
    int avg_patience_s
  }
  DIM_TIME {
    int time_key PK
    string interval
    int hour
    string daypart
  }
  FACT_INTERVAL {
    int date_key FK
    int queue_key FK
    int time_key FK
    float offered
    float answered
    float abandoned
    float agents_scheduled
    float required_on_phone
    float forecast_calls
    string source
  }
```

## Weekly planning sequence

```mermaid
sequenceDiagram
  actor Planner
  participant Engine
  participant Data as Call history
  actor Manager
  Planner->>Engine: Run weekly plan
  Engine->>Data: Read history
  Data-->>Engine: Half-hour records
  Engine->>Engine: Forecast, staff, roster, simulate
  Engine-->>Planner: Roster and risk view
  Planner->>Manager: Recommend plan
  alt approved
    Manager-->>Planner: Publish
  else changes needed
    Manager-->>Planner: Adjust target or rules
    Planner->>Engine: Rerun
  end
```

## Roster lifecycle

```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> RiskTested : simulate
  RiskTested --> Draft : risk too high
  RiskTested --> Approved : manager sign-off
  Approved --> Published
  Published --> Reviewed : week ends
  Reviewed --> [*]
```

## Pilot roadmap

```mermaid
gantt
  title Proposed pilot roadmap (not run)
  dateFormat YYYY-MM-DD
  axisFormat %d %b
  section Prepare
  Sign off requirements     :a1, 2027-01-04, 1w
  Load a real data export   :a2, after a1, 2w
  section Test
  Parallel run, one queue   :b1, after a2, 3w
  User acceptance test      :b2, after b1, 1w
  section Roll out
  Pilot the roster          :c1, after b2, 4w
  Decide on other queues    :milestone, after c1, 0d
```
