from .dataset import X402MarketDatasetBuilder
from .nft import NftCollectionBuilder
from .python_package import PythonPackageBuilder
from .report import ResearchReportBuilder


def default_registry():
    from .. import Registry
    r = Registry()
    for b in (PythonPackageBuilder(), X402MarketDatasetBuilder(), ResearchReportBuilder(), NftCollectionBuilder()):
        r.register(b)
    r.load_catalog()
    return r
