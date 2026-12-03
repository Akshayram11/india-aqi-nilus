from aqi_source import aqi_source
from nilus import CustomSource


class DataGovInAQI(CustomSource):
    """custom://DataGovInAQI : India real-time AQI snapshot, appended on every run.

    The API key comes from the env var DATAGOV_API_KEY (projected from a DataOS Secret).
    Lands in table `aqi_raw` of the schema named by sink.options.dest_table.
    """

    def handles_incrementality(self) -> bool:
        return False

    def nilus_source(self, uri: str, table: str, **kwargs):
        return aqi_source(uri, table, **kwargs)
