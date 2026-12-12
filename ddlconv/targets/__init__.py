from . import presto_iceberg, spark_iceberg

TARGETS = {
    presto_iceberg.NAME: presto_iceberg,
    spark_iceberg.NAME: spark_iceberg,
}
