"""Files of the application: what the user uploads and what is made from it."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from mmm.config import ExtraKind, SourceConfig, save_config
from mmm.features.design import CALENDAR
from mmm.ingest.build import Dataset, build_dataset
from mmm.ingest.extras import extra_rows, find_header
from mmm.ingest.platforms import describe_export, describe_spend, read_export
from mmm.ingest.readers import is_bundle, read_rows
from mmm.ingest.schema import DATE, OPTIONAL_METRICS, DataError
from mmm.synthetic import generate
from mmm.web.forms import (
    ClientForm,
    ExtraForm,
    FormError,
    PartForm,
    Plan,
    Platform,
    SalesForm,
    SourceForm,
    extra_columns,
    guess_roles,
    notes,
    slug,
    tidy,
    to_config,
)

LOGOS = {
    ".png": b"\x89PNG",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
}
DEMO = "tienda-de-ejemplo"


class Workspace:
    """Folders of every client under one root."""

    def __init__(self, root: Path) -> None:
        """Use the usual folders of the tool inside ``root``."""
        self.root = root.resolve()
        self.raw = self.root / "data" / "raw"
        self.processed = self.root / "data" / "processed"
        self.configs = self.root / "config" / "clients"
        self.runs = self.root / "runs"
        self.plans = self.root / "config" / "plans"

    def config_path(self, client: str) -> Path:
        """Configuration written by the application."""
        return self.configs / f"{client}.yaml"

    def _form_path(self, client: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", client):
            raise FormError("Cliente no válido")
        return self.configs / f"{client}.json"

    def clients(self) -> list[ClientForm]:
        """Clients created in the application, by name."""
        forms = [self.load(path.stem) for path in self.configs.glob("*.json")]
        return sorted(forms, key=lambda form: form.name.lower())

    def load(self, client: str) -> ClientForm:
        """Read a client."""
        path = self._form_path(client)
        if not path.is_file():
            raise FormError(f"No existe el cliente «{client}»")
        return ClientForm.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, form: ClientForm) -> None:
        """Write a client."""
        self.configs.mkdir(parents=True, exist_ok=True)
        path = self._form_path(form.client)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(form.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(path)

    def load_plans(self, client: str) -> list[Plan]:
        """Plans saved for a client, newest first."""
        self._form_path(client)  # rejects a name that is not one of a client
        path = self.plans / f"{client}.json"
        if not path.is_file():
            return []
        return [Plan.model_validate(item) for item in json.loads(path.read_text(encoding="utf-8"))]

    def save_plans(self, client: str, plans: list[Plan]) -> None:
        """Write the plans of a client."""
        self._form_path(client)
        self.plans.mkdir(parents=True, exist_ok=True)
        text = json.dumps([plan.model_dump(mode="json") for plan in plans], ensure_ascii=False)
        temporary = self.plans / f"{client}.tmp"
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(self.plans / f"{client}.json")

    def create(
        self, name: str, country: str, currency: str, channels: list[str] | None = None
    ) -> ClientForm:
        """Create a client, never on top of another one."""
        client = slug(name, "-")
        if not client:
            raise FormError("Escribe un nombre con letras o números")
        used = (self._form_path(client), self.config_path(client), self.raw / client)
        if any(path.exists() for path in used):
            raise FormError(f"Ya existe un cliente «{client}». Usa otro nombre")
        form = ClientForm(
            client=client,
            name=name.strip(),
            country=country,
            currency=currency,
            channels=channels or [],
        )
        self.save(form)
        return form

    def create_demo(self) -> ClientForm:
        """Create an invented shop to try the application, or return it if it exists."""
        if self._form_path(DEMO).exists():
            return self.load(DEMO)
        form = self.create("Tienda de ejemplo", "ES", "EUR")
        shop = generate("base", 42)
        extra = [name for name in map(str, shop.table) if name.endswith(OPTIONAL_METRICS)]
        table = shop.table.drop(columns=[*CALENDAR, *extra])
        table = table.round({name: 2 for name in table if name != DATE})
        content = table.to_csv(index=False).encode()
        form.sales = self.add_sales(form.client, "tienda inventada.csv", content)
        tidy(form)
        self.save(form)
        return form

    def store(self, client: str, kind: str, content: bytes, suffix: str = ".csv") -> str:
        """Save an upload under a new name. Earlier uploads are never touched."""
        if not content:
            raise FormError("El archivo está vacío")
        folder = self.raw / client
        folder.mkdir(parents=True, exist_ok=True)
        mark = hashlib.sha256(content).hexdigest()[:8]
        name = f"{kind}-{datetime.now():%Y%m%d-%H%M%S}-{mark}{suffix}"
        try:
            with (folder / name).open("xb") as file:
                file.write(content)
        except FileExistsError:
            pass  # same second and same content
        return name

    def add_sales(self, client: str, original: str, content: bytes) -> SalesForm:
        """Keep a sales file and guess what each column means."""
        _reject_spreadsheet(content)
        name = self.store(client, "ventas", content, _suffix(content))
        rows = [row for row in read_rows(self.raw / client / name) if any(row)]
        header = rows[0]
        if len(rows) < 2 or len(header) < 2:
            raise FormError("El archivo debe tener una fila de títulos y una fila por día o semana")
        if len(header) != len(set(header)) or not all(header):
            raise FormError("Hay columnas sin título o con el título repetido")
        roles = guess_roles(header)
        return SalesForm(
            file=name,
            original=original,
            columns=roles,
            samples=dict(zip(header, rows[1], strict=False)),
        )

    def add_source(
        self, client: str, platform: Platform, original: str, content: bytes
    ) -> SourceForm:
        """Keep an export and read which currency and campaigns it has."""
        _reject_spreadsheet(content)
        name = self.store(client, platform, content, _suffix(content))
        source = SourceConfig(platform=platform, file=name, channel=platform)
        try:
            currency, campaigns = describe_export(self.raw / client / name, source)
        except DataError as error:
            raise FormError(str(error).replace(name, original)) from error
        return SourceForm(
            file=name, original=original, account_currency=currency, campaigns=campaigns
        )

    def add_extra(self, client: str, kind: ExtraKind, original: str, content: bytes) -> ExtraForm:
        """Keep an additional file and guess what each column means."""
        _reject_spreadsheet(content)
        name = self.store(client, kind, content, _suffix(content))
        try:
            rows = extra_rows(kind, self.raw / client / name)
        except DataError as error:
            raise FormError(str(error).replace(name, original)) from error
        at = find_header(kind, rows)
        header, body = rows[at], [row for row in rows[at + 1 :] if any(row)]
        if not body or sum(map(bool, header)) < 2:
            raise FormError(f"«{original}» debe tener una fila de títulos y datos debajo")
        named = [column for column in header if column]
        if len(named) != len(set(named)):
            raise FormError(f"«{original}» tiene columnas con el título repetido")
        return ExtraForm(
            file=name,
            original=original,
            columns=extra_columns(kind, header),
            samples={
                column: value for column, value in zip(header, body[0], strict=False) if column
            },
        )

    def add_region_report(
        self, form: ClientForm, platform: Platform, original: str, content: bytes
    ) -> PartForm:
        """Keep the report of a platform split by region, once it can be read."""
        source = form.sources.get(platform)
        if source is None:
            raise FormError("Sube antes el informe normal de esta plataforma")
        _reject_spreadsheet(content)
        name = self.store(form.client, f"{platform}-zonas", content, _suffix(content))
        reading = SourceConfig(
            platform=platform,
            file=name,
            channel=platform,
            decimal=source.decimal,
            date_format=source.date_format,
        )
        try:
            path = self.raw / form.client / name
            read_export(path, reading, source.account_currency or form.currency, False, True)
        except DataError as error:
            raise FormError(readable(form, str(error).replace(name, original))) from error
        return PartForm(file=name, original=original)

    def add_spend(self, client: str, channel: str, original: str, content: bytes) -> SourceForm:
        """Keep a file with the spend of a channel and recognise its columns."""
        _reject_spreadsheet(content)
        name = self.store(client, f"gasto-{channel}", content, _suffix(content))
        try:
            titles, columns, currency = describe_spend(self.raw / client / name)
        except DataError as error:
            raise FormError(str(error).replace(name, original)) from error
        return SourceForm(
            file=name,
            original=original,
            account_currency=currency,
            titles=titles,
            columns=columns,  # type: ignore[arg-type]
        )

    def add_logo(self, client: str, original: str, content: bytes) -> str:
        """Keep a logo and return its path."""
        suffix = Path(original).suffix.lower()
        if suffix not in LOGOS or not content.startswith(LOGOS[suffix]):
            raise FormError("El logo debe ser un archivo PNG o JPG")
        return str(self.raw / client / self.store(client, "logo", content, suffix))

    def prepare(self, form: ClientForm) -> Dataset:
        """Write the configuration, read every file and save the table if it has no errors."""
        form.checked = None
        self.save(form)
        config = to_config(form)
        save_config(config, self.config_path(form.client))
        try:
            dataset = build_dataset(config, self.raw)
        except DataError as error:
            raise FormError(readable(form, str(error))) from error
        dataset.issues.extend(notes(form))
        if not dataset.has_errors:
            dataset.save(self.processed / form.client)
            form.checked = fingerprint(form)
            self.save(form)
        return dataset


def _reject_spreadsheet(content: bytes) -> None:
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise FormError(
            "Es un Excel antiguo (.xls). Ábrelo y guárdalo como .xlsx o CSV antes de subirlo"
        )


def _suffix(content: bytes) -> str:
    if not content.startswith(b"PK"):
        return ".csv"
    return ".zip" if is_bundle(content) else ".xlsx"


def fingerprint(form: ClientForm) -> str:
    """Changes when anything that affects the data or the result changes."""
    data = form.model_dump(mode="json", exclude={"checked", "name", "color", "logo", "margin"})
    for name in ("commercial_dates", "channels", "answers", "experiments", "extras"):
        if not data[name]:  # clients saved before these fields keep their check
            del data[name]
    for source in data["sources"].values():
        for name in ("more", "regions"):
            if not source[name]:
                del source[name]
    budget = form.answers.get("presupuesto")
    if budget and budget.value == "si":  # it did not change the calculation before
        data["shared_demand"] = True
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def readable(form: ClientForm, message: str) -> str:
    """Name the files as the user knows them."""
    files: list[SalesForm | SourceForm | ExtraForm | PartForm | None] = [form.sales]
    for source in form.sources.values():
        files += [source, *source.more, *source.regions]
    for extra in form.extras.values():
        files += [extra, *extra.more]
    for item in files:
        if item is not None:
            message = message.replace(item.file, f"«{item.original}»")
    return re.sub(
        r"(Indica el (?:separador|correcto) con|o indica) «(decimal|date_format)» en la "
        r"configuración",
        "Elige el formato en «Si los números o las fechas no se entienden»",
        message,
    )
