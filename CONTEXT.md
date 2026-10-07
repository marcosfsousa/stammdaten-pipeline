# Stammdaten Pipeline

Turns supplier product data in mixed formats into validated, format-neutral article records, and exports them to shop systems (JTL-Ameise first). Every step leaves an audit trail a non-technical owner can read.

## Language

### Parties

**Supplier**:
Whoever sends the source file. Supplier Mappings are keyed by the Supplier.
_Avoid_: Manufacturer (when meaning the sender), vendor, Lieferant

**Manufacturer**:
The maker of a product; a field on the Article Record. One Supplier may deliver products from many Manufacturers.
_Avoid_: Supplier, brand, Hersteller

### Records and output

**Article Record**:
The pipeline's single, format-neutral internal representation of one product. Independent of any shop system's import format.
_Avoid_: JTL article, Ameise row, product

**Exporter**:
A translation from Article Records into one target format (Ameise CSV, JSON, plain CSV). The target format never shapes the Article Record.
_Avoid_: Writer, output adapter

**Field Kind**:
How a value in an Article Record came to be: read verbatim, derived by a rule, coded from a lookup, or interpreted by the model.
_Avoid_: Source type, origin

### Mapping and review

**Supplier Mapping**:
How one Supplier's columns map to Article Record fields. It becomes valid only through a Mapping Confirmation, and is reused until the Supplier's format changes.
_Avoid_: Schema mapping, column config

**Mapping Proposal**:
A suggested column-to-field assignment for a Supplier that has no confirmed mapping yet. It carries a Confidence.
_Avoid_: Suggestion, guess

**Confidence**:
Value-based evidence that a Mapping Proposal is right: the share of the column's values that pass the target field's validation rules. A model's self-report is not Confidence.
_Avoid_: Score, certainty, probability

**Mapping Confirmation**:
A human's one-time approval of a Supplier Mapping, per Supplier.
_Avoid_: Review, approval

**Value Review**:
A human's decision on one uncertain field value in one row, e.g. an identifier repaired by a rule.
_Avoid_: Mapping Confirmation, QA

**Rejection**:
The automatic blocking of a whole row because an import-critical field is invalid. No human is involved. Invalid leads to Rejection; uncertain leads to Value Review.
_Avoid_: Review, error, skip

### Runs

**Batch**:
One pipeline run, identified by a batch ID that tags every change it makes, so that all of them can be undone together.
_Avoid_: Job, import
