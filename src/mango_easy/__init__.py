from app.core.db import get_database
from app.core.types import (
    ItemsOfConfessionData,
    AllowCollection,
    ProtectionType,
)
from app.models.confession import ConfessionDataSchema

from typing import Any, get_args, Optional
from types import TracebackType
from collections.abc import Callable
from dataclasses import asdict
from functools import wraps

__all__ = ["Confession"]


# TEST
class Confession:
    """
    For examples:

    >>> from app.services.confession import Confession
    >>> from app.models.confession import ConfessionDataSchema
    >>>
    >>> with Confession(
    >>>        {"cfs_id": 124},
    >>>        {"_id": 0, "cfs_id": 1},
    >>>) as cfs:
    >>>
    >>>    #Get confession
    >>>    exp_1 = cfs["cfs_id"]
    >>>    exp_2 = cfs.get("cfs_id", 0)
    >>>
    >>>    #Set confession
    >>>    cfs["cfs_id"] = 2
    >>>    cfs.update({
    >>>         "cfs_id": 1,
    >>>         "cfs_content": "hello",
    >>>    })
    >>>
    >>>    #Delete confession
    >>>    del cfs["cfs_id"] # delete one item
    >>>    cfs.delete() # delete collection
    >>>
    >>>    #Check confession exites
    >>>    cfs.exists() # bool
    >>>
    >>>    # Set new collection
    >>>    cfs.append(ConfessionDataSchema(cfs_content="LaiVanSam"))

    """

    collection: str
    filter: dict[ItemsOfConfessionData, Any]
    db: Any
    default_return: Optional[Any]
    _snapshot: Optional[dict]
    VALID_ITEMS: set[str]
    _MISSING: object

    def __init__(
        self,
        filter: dict[ItemsOfConfessionData, Any],
        protection: Optional[ProtectionType] = None,  # with block
        /,
        default_return: Optional[Any] = None,
        name_collection: AllowCollection = "docs",
        db: Optional[Any] = None,
        *args,
        **kwargs,
    ) -> None:

        if not filter:
            raise ValueError("No filters provided")

        if not isinstance(filter, dict):
            raise TypeError("filters must be a dict")

        if name_collection not in (
            VALID_COLLECTION := get_args(AllowCollection.__value__)
        ):
            raise ValueError(
                f"Invalid collection: {name_collection}. Expected one of {VALID_COLLECTION}"
            )

        VALID_ITEMS = set(get_args(ItemsOfConfessionData.__value__))

        if protection is not None:
            if not isinstance(protection, dict):
                raise TypeError("protection must be a dict")

            for k, v in protection.items():

                if (k not in VALID_ITEMS) or (v not in (0, 1)):
                    raise ValueError(
                        f"Invalid entry ({k!r}: {v!r}): key must be in {VALID_ITEMS} and value must be 0 or 1."
                    )

        self.db = db if db is not None else get_database()
        self.default_return = default_return
        self.collection = name_collection
        self.filter = filter
        self.protection = protection if protection is not None else {"_id": 0}
        self._snapshot: Optional[dict] = (
            None  # TODO: sửa lỗi liên quan đến with: giả sử khi người dùng sửa cfs_id ở khối with thi dữ liệu ở server thsy đổi nhưng bản _snapshot không thay đổi  # with
        )
        # TODO: có thể thay luôn _snapshot khi cfs_id hay gì đó lien quan đến danh tính collection bị thay đổi.
        self.VALID_ITEMS = VALID_ITEMS
        self._MISSING = object()

    def __enter__(self):  # with

        if not isinstance(self.protection, dict):
            raise TypeError("protection must be a dict")

        self._snapshot = (
            self.db[self.collection].find_one(
                filter=self.filter, projection=self.protection
            )
            or {}
        )

        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        self._snapshot = None

    @staticmethod
    def _check_filters(func: Callable):
        @wraps(func)
        def wrapper(instance: "Confession", *args, **kwargs):

            if not instance.filter:
                raise ValueError(f"`filters` is required for {func.__name__}().")

            if not isinstance(instance.filter, dict):
                raise TypeError("filters must be a dict")

            if not (instance.filter.keys() <= instance.VALID_ITEMS):
                invalid = set(instance.filter.keys()) - instance.VALID_ITEMS
                raise KeyError(
                    f"Invalid keys: {invalid}. Expected subset of {instance.VALID_ITEMS}"
                )

            return func(instance, *args, **kwargs)

        return wrapper

    @staticmethod
    def _check_valid_item(func: Callable):
        @wraps(func)
        def wrapper(
            instance: "Confession",
            item: ItemsOfConfessionData | dict[ItemsOfConfessionData, Any],
            *args,
            **kwargs,
        ):

            if isinstance(item, dict):
                if not (item.keys() <= instance.VALID_ITEMS):
                    invalid = set(item.keys()) - instance.VALID_ITEMS
                    raise KeyError(
                        f"Invalid keys: {invalid}. Expected subset of {instance.VALID_ITEMS}"
                    )

            elif item not in instance.VALID_ITEMS:
                raise KeyError(
                    f"Invalid item: {item}. Expected one of {instance.VALID_ITEMS}"
                )

            return func(instance, item, *args, **kwargs)

        return wrapper

    @_check_filters
    @_check_valid_item
    def _fetch_field(self, item: ItemsOfConfessionData, default: Any = None, /) -> Any:

        if self._snapshot is not None:
            val: Any = self._snapshot.get(item, self._MISSING)
            return default if val is self._MISSING else val

        doc = self.db[self.collection].find_one(
            filter=self.filter,
            projection={"_id": 0, item: 1},
        )

        val: Any = doc.get(item, self._MISSING)
        return default if val is self._MISSING else val

    @_check_filters
    def __getitem__(self, item: ItemsOfConfessionData) -> Optional[Any]:
        return self._fetch_field(item, self.default_return)

    @_check_filters
    def get(
        self,
        item: ItemsOfConfessionData,
        default: Optional[Any] = None,
    ) -> Optional[Any]:

        return self._fetch_field(
            item, default if default is not None else self.default_return
        )

    #############################################################################
    @_check_filters
    @_check_valid_item
    def __setitem__(self, item: ItemsOfConfessionData, value: Any) -> None:

        result = self.db[self.collection].update_one(  # N+1 query
            filter=self.filter,
            update={
                "$set": {
                    item: value,
                }
            },
        )

        if result.modified_count > 0:

            if self._snapshot is not None:
                self._snapshot[item] = value

            if item in self.filter:
                self.filter[item] = value

    @_check_filters
    @_check_valid_item
    def update(self, items: dict[ItemsOfConfessionData, Any]) -> None:

        result = self.db[self.collection].update_one(
            filter=self.filter,
            update={"$set": items},
        )

        if result.modified_count > 0:

            if self._snapshot is not None:
                self._snapshot.update(items)

            for k, v in items.items():

                if k in self.filter:
                    self.filter[k] = v  # type: ignore

    @_check_filters
    @_check_valid_item
    def __delitem__(self, key: ItemsOfConfessionData) -> None:

        self.db[self.collection].update_one(
            filter=self.filter,
            update={
                "$unset": {
                    key: "",
                }
            },
        )

        if self._snapshot is not None:
            self._snapshot.pop(key, None)

        if key in self.filter:
            self.filter.pop(key, None)

    @_check_filters
    def delete(self) -> int:
        deleted: int = (
            self.db[self.collection].delete_one(filter=self.filter).deleted_count
        )
        if deleted and self._snapshot is not None:
            self._snapshot.clear()
        return deleted

    #############################################################################################

    def append(
        self, cfs_data: ConfessionDataSchema, /, *args, **kwargs
    ) -> dict[str, str]:

        if not isinstance(cfs_data, ConfessionDataSchema):
            raise TypeError("cfs_data must be a ConfessionDataSchema")

        self.db[self.collection].insert_one(asdict(cfs_data))

        return {"cfs_id": cfs_data.cfs_id}

    @_check_filters
    def exists(self) -> bool:

        if self._snapshot is not None:
            return bool(self._snapshot)

        return (
            self.db[self.collection].find_one(
                filter=self.filter,
                projection={"_id": 1},
            )
            is not None
        )


# TODO: add __iter__() to used for
# TODO: check các hàm như delete, __delitem__, update, __setitem__ có chỉnh sửa đến filter làm biến dạng data, infomation.