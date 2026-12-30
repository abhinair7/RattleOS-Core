"""The same for files that no single computer holds, with Spark: spark-submit clean_spark.py IN OUT DAY. A day that runs twice gives the same result,
since it replaces its own part and nothing else."""

from __future__ import annotations

import sys

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window


def clean(raw: DataFrame) -> DataFrame:
    """One row for each order line, the newest one if it came several times, with a reason beside each row that can't be used."""
    newest = Window.partitionBy("order", "line").orderBy(F.col("read_at").desc())
    rows = raw.withColumn("n", F.row_number().over(newest)).where("n = 1").drop("n")
    rows = rows.withColumn("customer", F.trim(F.regexp_replace("customer", r"\s+", " "))).withColumn("day", F.to_date("day", "yyyy-MM-dd"))
    rows = rows.withColumn("amount", F.regexp_replace("amount", r"[^\d.\-]", "").cast("decimal(18,2)"))
    return rows.withColumn("reason", F.when(F.col("amount").isNull(), "no amount").when(F.col("day").isNull(), "no day").when(F.length("customer") == 0, "no customer"))


def main(source: str, target: str, day: str) -> None:
    spark = SparkSession.builder.appName("orders").config("spark.sql.sources.partitionOverwriteMode", "dynamic").config("spark.sql.ansi.enabled", "false").getOrCreate()
    rows = clean(spark.read.json(f"{source}/{day}")).withColumn("read_on", F.lit(day)).cache()
    rows.where("reason IS NULL").drop("reason").write.mode("overwrite").partitionBy("read_on").parquet(f"{target}/good")
    rows.where("reason IS NOT NULL").write.mode("overwrite").partitionBy("read_on").parquet(f"{target}/odd")
    rows.groupBy("reason").count().show(truncate=False)
    spark.stop()


if __name__ == "__main__":
    main(*sys.argv[1:4])
