"""Create the Cosmos DB database + container with DiskANN vector index.

Idempotent: safe to re-run.
"""
from __future__ import annotations

from azure.cosmos import CosmosClient, PartitionKey, ThroughputProperties, exceptions

from bench import config

# Container throughput. Autoscale = max RU/s, throttles up to this.
MAX_RU_AUTOSCALE = 20_000


def main() -> None:
    client = CosmosClient(config.COSMOS_ENDPOINT, credential=config.COSMOS_KEY)

    print(f"Creating database '{config.COSMOS_DB}'...")
    db = client.create_database_if_not_exists(id=config.COSMOS_DB)

    vector_embedding_policy = {
        "vectorEmbeddings": [
            {
                "path": "/values",
                "dataType": "float32",
                "distanceFunction": "cosine",
                "dimensions": config.DIM,
            }
        ]
    }

    indexing_policy = {
        "indexingMode": "consistent",
        "automatic": True,
        "includedPaths": [{"path": "/*"}],
        # Vector field is large; exclude from regular index (per Cosmos docs).
        "excludedPaths": [{"path": '/"_etag"/?'}, {"path": "/values/*"}],
        "vectorIndexes": [
            {
                "path": "/values",
                "type": "diskANN",
            }
        ],
    }

    print(f"Creating container '{config.COSMOS_CONTAINER}' with DiskANN index "
          f"(autoscale max {MAX_RU_AUTOSCALE} RU/s)...")
    try:
        container = db.create_container(
            id=config.COSMOS_CONTAINER,
            partition_key=PartitionKey(path="/id"),
            indexing_policy=indexing_policy,
            vector_embedding_policy=vector_embedding_policy,
            offer_throughput=ThroughputProperties(auto_scale_max_throughput=MAX_RU_AUTOSCALE),
        )
        print("Container created.")
    except exceptions.CosmosResourceExistsError:
        container = db.get_container_client(config.COSMOS_CONTAINER)
        print("Container already exists.")

    props = container.read()
    print("Container settings:")
    print("  partitionKey:", props.get("partitionKey"))
    print("  vectorEmbeddingPolicy:", props.get("vectorEmbeddingPolicy"))
    print("  vectorIndexes:", props.get("indexingPolicy", {}).get("vectorIndexes"))


if __name__ == "__main__":
    main()
