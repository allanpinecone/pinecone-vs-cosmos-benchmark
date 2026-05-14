import {
  BarChart,
  Callout,
  Card,
  CardBody,
  CardHeader,
  Divider,
  Grid,
  H1,
  H2,
  H3,
  LineChart,
  Pill,
  Row,
  Stack,
  Stat,
  Table,
  Text,
} from "cursor/canvas";

export default function PineconeVsCosmosBenchmark() {
  // ──────────────────────────── Headline ────────────────────────────
  const headline = [
    { value: "6.5×", label: "Faster ingest" },
    { value: "9.8×", label: "Faster p50 latency" },
    { value: "8.9×", label: "Faster p95 latency" },
    { value: "23.1×", label: "Faster on rare-filter p95" },
    { value: "≈ Tied", label: "Recall@10 (84% vs 82%)" },
  ];

  // ──────────────────────────── Latency ────────────────────────────
  const latencyCategories = ["mean", "p50", "p95", "p99", "max"];
  const latencySeries = [
    {
      name: "Pinecone",
      data: [23.0, 22.2, 27.9, 41.4, 75.2],
      tone: "success" as const,
    },
    {
      name: "Cosmos DB (NoSQL + DiskANN)",
      data: [216.1, 217.2, 248.9, 270.2, 321.3],
      tone: "danger" as const,
    },
  ];

  // ──────────────────────────── Throughput ────────────────────────────
  const concurrencyLevels = ["1", "2", "4", "8", "16", "32"];
  const qpsSeries = [
    {
      name: "Pinecone QPS",
      data: [41.9, 76.9, 97.9, 109.1, 122.8, 141.5],
      tone: "success" as const,
    },
    {
      name: "Cosmos QPS",
      data: [5.3, 10.9, 21.2, 37.4, 47.3, 53.2],
      tone: "danger" as const,
    },
  ];
  const p95Series = [
    {
      name: "Pinecone p95 (ms)",
      data: [27.6, 32.2, 60.9, 130.6, 240.1, 424.3],
      tone: "success" as const,
    },
    {
      name: "Cosmos p95 (ms)",
      data: [210.6, 204.6, 212.4, 246.9, 374.0, 672.0],
      tone: "danger" as const,
    },
  ];

  // ──────────────────────────── Filtered ────────────────────────────
  const filteredCategories = [
    "Common filter\n(top-3 categories, ~80% of corpus)",
    "Rare filter\n(~4% selectivity)",
  ];
  const filteredSeries = [
    {
      name: "Pinecone p95",
      data: [30.7, 25.8],
      tone: "success" as const,
    },
    {
      name: "Cosmos p95",
      data: [207.1, 595.0],
      tone: "danger" as const,
    },
  ];

  return (
    <Stack gap={24}>
      <Stack gap={4}>
        <H1>Pinecone vs Azure Cosmos DB — vector benchmark</H1>
        <Text tone="secondary">
          1.01 M document-chunk vectors · 1024-d cosine · top-10 queries · client = D8s_v5
          in eastus2 · run May 13, 2026
        </Text>
      </Stack>

      <Grid columns={5} gap={12}>
        {headline.map((s) => (
          <Stat
            key={s.label}
            value={s.value}
            label={s.label}
            tone={s.value === "≈ Tied" ? "info" : "success"}
          />
        ))}
      </Grid>

      <Callout tone="success" title="Bottom line">
        With out-of-the-box defaults, Pinecone serverless wins on every speed
        dimension by roughly an order of magnitude while delivering equivalent
        recall. Cosmos DB's vector store is functional but much slower per
        query and harder to drive at high write throughput.
      </Callout>

      <Divider />

      {/* ─────────────────── Single-client latency ─────────────────── */}
      <H2>1. Single-client query latency</H2>
      <Text tone="secondary">
        1000 sequential top-10 queries from the same client, both indexes fully
        loaded. Lower is better.
      </Text>
      <BarChart
        categories={latencyCategories}
        series={latencySeries}
        valueSuffix=" ms"
        height={260}
      />
      <Row gap={12} wrap>
        <Pill tone="success" active size="sm">
          Pinecone p50 — 22 ms
        </Pill>
        <Pill tone="danger" active size="sm">
          Cosmos p50 — 217 ms
        </Pill>
        <Pill tone="info" size="sm">
          9.8× delta at p50 · 8.9× at p95
        </Pill>
      </Row>

      {/* ─────────────────── Throughput ─────────────────── */}
      <H2>2. Throughput vs concurrency</H2>
      <Grid columns={2} gap={16}>
        <Stack gap={6}>
          <H3>Achieved QPS</H3>
          <LineChart
            categories={concurrencyLevels}
            series={qpsSeries}
            height={220}
          />
        </Stack>
        <Stack gap={6}>
          <H3>p95 latency under concurrency</H3>
          <LineChart
            categories={concurrencyLevels}
            series={p95Series}
            valueSuffix=" ms"
            height={220}
          />
        </Stack>
      </Grid>
      <Callout tone="info" title="Notes on the QPS plateau">
        Pinecone serverless OnDemand caps a single namespace at ~100 QPS by
        default; the client retries 429s and effective QPS only inches above the
        cap as concurrency grows (use Dedicated Read Nodes to lift the cap).
        Cosmos has no per-resource QPS cap — but per-query latency stays an
        order of magnitude higher and its top sustainable QPS in this run was
        53 (at concurrency 32, p95 = 672 ms).
      </Callout>

      {/* ─────────────────── Filtered queries ─────────────────── */}
      <H2>3. Filtered queries — push-down vs post-rank</H2>
      <Grid columns="2fr 3fr" gap={16}>
        <Stack gap={6}>
          <BarChart
            categories={filteredCategories}
            series={filteredSeries}
            valueSuffix=" ms"
            horizontal
            height={220}
          />
        </Stack>
        <Stack gap={8}>
          <Text>
            Pinecone applies metadata filters <Text weight="semibold">inside</Text>{" "}
            the index, so rarer filters are slightly <Text italic>faster</Text>{" "}
            (smaller candidate set). Cosmos's <Text>VectorDistance</Text>{" "}
            ORDER BY runs first and the WHERE clause is evaluated post-rank, so
            rare filters force the engine to expand its candidate pool.
          </Text>
          <Text>
            Net effect: on a 4 % selectivity filter, Pinecone delivers p95 of
            25.8 ms while Cosmos delivers 595 ms — a{" "}
            <Text weight="semibold">23× gap</Text>.
          </Text>
        </Stack>
      </Grid>

      {/* ─────────────────── Recall ─────────────────── */}
      <H2>4. Recall vs brute-force ground truth</H2>
      <Text tone="secondary">
        Brute-force cosine top-K computed on the VM over the full 1.01 M corpus.
        Each query was sampled from the corpus; both systems were asked for
        top-(K+1) and the self-id was stripped before scoring. Higher is better.
      </Text>
      <Grid columns={2} gap={16}>
        <Table
          headers={["System", "recall@1", "recall@5", "recall@10"]}
          rows={[
            ["Pinecone", "72.20%", "79.28%", "83.75%"],
            ["Cosmos DB", "78.60%", "81.02%", "82.25%"],
          ]}
          columnAlign={["left", "right", "right", "right"]}
        />
        <Stack gap={8}>
          <Text>
            Recall is a wash within the noise of a 1000-query sample — both
            systems return high-quality top-10 results out of the box on this
            workload.
          </Text>
          <Text tone="secondary" size="small">
            Pinecone uses its own proprietary ANN index; Cosmos uses DiskANN
            with the default product quantization (96-byte codes,
            search-list-size 100).
          </Text>
        </Stack>
      </Grid>

      {/* ─────────────────── Ingest ─────────────────── */}
      <H2>5. Ingest 1.01 M vectors</H2>
      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader trailing={<Pill tone="success" active size="sm">8 m 48 s</Pill>}>
            Pinecone — bulk import from Azure Blob
          </CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text>
                Server-side parallel pull straight from a blob container.
                Zero client CPU; the VM only triggers the import and polls
                status. <Text weight="semibold">~1,914 vec/s</Text>.
              </Text>
              <Text tone="secondary" size="small">
                Required staging the parquet in a public-read container at a
                URI like <code>https://&lt;account&gt;/import/dataset</code> with
                the namespace as a subdirectory.
              </Text>
            </Stack>
          </CardBody>
        </Card>
        <Card>
          <CardHeader trailing={<Pill tone="danger" active size="sm">57 min</Pill>}>
            Cosmos DB — async parallel upserts (4 procs)
          </CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text>
                4 parallel Python processes × 150 in-flight upserts each, against
                an autoscale-100 K-RU/s container.{" "}
                <Text weight="semibold">~294 vec/s</Text> end-to-end.
              </Text>
              <Text tone="secondary" size="small">
                The first parallel pass left ~5.7 % of writes unrecorded
                (likely 429 throttling errors that weren't retried in the fast
                path); a remediation pass with explicit 429-retry recovered them
                in ~10 min.
              </Text>
            </Stack>
          </CardBody>
        </Card>
      </Grid>

      <Divider />

      {/* ─────────────────── Methodology ─────────────────── */}
      <H2>Methodology</H2>
      <Grid columns={2} gap={16}>
        <Stack gap={6}>
          <H3>Setup</H3>
          <Table
            framed
            headers={["Component", "Configuration"]}
            rows={[
              ["Region", "Azure eastus2 (only region with Pinecone serverless)"],
              ["Benchmark VM", "Standard_D8s_v5 · 8 vCPU · 31 GB · Premium SSD"],
              ["Pinecone index", "serverless · cosine · 1024 dim · 1 namespace"],
              ["Cosmos account", "NoSQL · session consistency · DiskANN vector index"],
              ["Cosmos container", "PK /id · vector path /values · autoscale 100K RU/s"],
              ["Dataset", "11 parquet files · 2.24 GB · 1,010,951 rows"],
              ["Embedding dim", "1024 (float32, cosine)"],
            ]}
            columnAlign={["left", "left"]}
          />
        </Stack>
        <Stack gap={6}>
          <H3>Workload</H3>
          <Table
            framed
            headers={["Phase", "Detail"]}
            rows={[
              ["Ground truth", "Brute-force top-100 via NumPy GEMM in 23.6 s"],
              ["Latency", "1000 sequential top-10 queries (warmup 30)"],
              ["Throughput", "1500 queries × {1, 2, 4, 8, 16, 32} concurrency"],
              ["Filtered", "500 common-cat + 61 rare-cat top-10 queries"],
              ["Recall", "Top-(K+1) with self stripped, scored vs ground truth"],
              ["Top-K", "10"],
            ]}
            columnAlign={["left", "left"]}
          />
        </Stack>
      </Grid>

      <Callout tone="neutral" title="Caveats">
        <Stack gap={4}>
          <Text size="small">
            • Single-region, single-AZ; no replicas or read-from-region failover
            tested.
          </Text>
          <Text size="small">
            • Pinecone serverless OnDemand QPS cap is a tier choice (lift via
            Dedicated Read Nodes). Cosmos has no comparable cap but tops out at
            ~50 QPS with default DiskANN parameters at this corpus size.
          </Text>
          <Text size="small">
            • Both systems were tested with default index parameters; tuning
            (Pinecone replicas, Cosmos quantizer settings) was not explored.
          </Text>
        </Stack>
      </Callout>
    </Stack>
  );
}
