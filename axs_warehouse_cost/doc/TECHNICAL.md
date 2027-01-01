# AXSync Warehouse Average Costing: Technical Guide

Module `axs_warehouse_cost`, version 1.0.0, license OPL-1. Depends on `stock_account` and `purchase_stock`. No
changes to Odoo core files: model inheritance, view inheritance and new models only.

## Structure

| Path | Content |
|---|---|
| `models/tools.py` | Version helpers: storable products, warehouse of a location, move line quantities, unit rounding, grouped counts, binary values, an XLSX reader |
| `models/position.py` | `axwc.position` (cost per company, product and warehouse) with the costing engine `_apply`; `axwc.history` (ledger) with `_positions_at` |
| `models/stock_move.py` | Costing of done moves; on Odoo 16 to 18 outgoing valuation layers at warehouse cost and inventory gains at warehouse cost |
| `models/valuation_layer.py` | `axwc.valuation._post_value`; on Odoo 16 to 18 the out layer value, value-only layers from landed costs and vendor bills, the revaluation wizard |
| `models/adjustment.py` | `axwc.adjustment`, `axwc.adjustment.line` |
| `models/landed_cost.py` | `axwc.landed.cost`, cost lines and allocation lines |
| `models/product.py`, `models/purchase.py` | Product tab, warehouse field on purchase orders |
| `wizard/wizards.py` | Rebuild, valuation report (view, PDF, Excel), cost import and export |

## Engine

`axwc.position._apply(entries)` processes entries in order with one search for the positions concerned, keeps the
running quantity, value and cost in memory, writes each position once and creates the history in one call.

| Kind | Effect |
|---|---|
| `in` | value += quantity x unit cost; cost = value / quantity; with no or negative stock the cost becomes the unit cost |
| `out` | value -= quantity x unit (the warehouse cost, or the valuation layer unit on Odoo 16 to 18 with warehouse valuation); cost unchanged; at zero quantity the value is cleared |
| `value` | value changes, cost = value / quantity (landed costs, revaluations, price corrections) |
| `set` | cost = new cost, value = quantity x cost (cost adjustments) |

`stock.move._action_done` costs done moves that have no history yet. Each move is split by move line into (source
warehouse, destination warehouse, quantity) for internal locations; moves inside one warehouse are ignored. Entries
are ordered: receipts, then transfers, then outgoing moves. The receiving entry of a transfer takes the unit of the
sending entry. Arrivals from transit look up the transfer-out history of the origin moves.

Incoming unit cost: the warehouse cost for inventory gains; the transit cost; else the incoming valuation layers of
the move (Odoo 16 to 18) or the move value (Odoo 19 and 20); else the move price unit or the product cost.

## Accounting (Odoo 16 to 18, company setting `axwc_accounting`)

- `stock.move._create_out_svl` groups outgoing moves by warehouse cost (one position search for the batch) and passes
  it in the context; `product.product._prepare_out_svl_vals` uses it for AVCO products.
- `stock.move._get_price_unit` returns the warehouse cost for inventory gains (as a float or per lot, depending on
  the version).
- `axwc.position._sync_company_cost` writes the product cost (with `disable_auto_svl`) as the average of the
  warehouses, at once and again before commit, so that later cost updates in the same transaction (for example
  landed costs) are overwritten.
- `stock.valuation.layer.create` adds value-only layers linked to a done incoming move to the receiving warehouse.
- `axwc.valuation._post_value` creates a value-only layer and, for automated valuation, a posted journal entry
  between the category valuation account and the counterpart.
- The revaluation wizard gets `axwc_warehouse_id`; the added value goes to that warehouse or is shared by quantity.

On Odoo 19 and 20 these overrides are not part of the branch (`# svl-begin` blocks removed); the costing engine,
history, reports, adjustments and landed costs work the same.

## Security

- Groups `group_axwc_user` (implied by `stock.group_stock_user`) and `group_axwc_manager` (implied by
  `stock.group_stock_manager`).
- Positions and history: read only for users; written by the module with elevated rights.
- Adjustments: full for users (unlink refused once applied; approval checked in code); landed costs: read for users,
  full for managers; rebuild: managers (checked in code).
- Company rules on positions, history, adjustments and landed costs.

## Version differences handled in the branches

| Topic | Handling |
|---|---|
| Valuation | 16 to 18 valuation layers and accounting integration; 19 and 20 move values, no layers |
| Storable products | 16 and 17 `type = 'product'`; 18+ `is_storable` |
| Move quantities | 16 `qty_done`; 17+ `quantity_product_uom` |
| Price unit | 16 and 17 a float; 18 a dict per lot |
| Unit rounding | 20 uses the decimal precision |
| Move fields | 19+ no `name`; 20 `uom_id` |
| Group users | 19+ `all_user_ids` |
| Binary values | 20 binary value objects |
| Aggregates | 18+ `aggregator` |
| Views | 16 and 17 `tree`, 16 `attrs` and settings layout, 20 icons |
| Access | 20 `ir.access.csv` generated from the access list and rules |

## Tests

    odoo-bin -d <db> -u axs_warehouse_cost --test-tags axs_warehouse_cost --stop-after-init

21 tests: receipts per warehouse, deliveries at warehouse cost with layers and product cost, transfers between
warehouses and inside one, transit, inventory gains and losses, customer returns, negative stock, a disabled company,
the purchase warehouse field, the product tab and company cost, adjustments with and without approval, rejection,
transfer landed costs with two products, revaluation by warehouse and journal entries (Odoo 16 to 18), valuation at
a date and the three report types in Excel and PDF, export and import (XLSX and CSV) with errors, rebuild from
history and from stock, access rights and the company rule, settings and a 20 product purchase and delivery.
