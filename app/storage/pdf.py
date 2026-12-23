from contextlib import closing
from hashlib import sha256

from app.storage.errors import InvoiceConflict, InvoiceNotFound
from app.storage.s3 import storage_errors


def cached_pdf(store, key, owner, source, generate):
    """Use conditional replacement only for documents owned by this invoice."""
    params = dict(Bucket=store.bucket, Key=key)
    fingerprint = sha256(("v1:" + source).encode()).hexdigest()
    condition = {"IfNoneMatch": "*"}
    try:
        with storage_errors("get"):
            result = store.client.get_object(**params)
            with closing(result["Body"]) as body:
                metadata = result.get("Metadata", {})
                if metadata.get("invoice") != owner:
                    raise InvoiceConflict()
                if metadata.get("source") == fingerprint:
                    return body.read()
                condition = {"IfMatch": result["ETag"]}
    except InvoiceNotFound:
        pass
    data = generate()
    with storage_errors("update"):
        store.client.put_object(**params, **condition, ContentType="application/pdf",
                                Metadata={"invoice": owner, "source": fingerprint}, Body=data)
    return data
