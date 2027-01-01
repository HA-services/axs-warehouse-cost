# AXSync Warehouse Average Costing: User Manual

Version 1.0.0 for Odoo 16, 17, 18, 19 and 20. Publisher: AXSync (https://axsync.com).

## 1. Product introduction

Odoo keeps one average cost per product for the whole company. When the same product is bought at different prices
for different warehouses, or carries freight to reach a remote depot, that single figure hides what stock really
costs in each place.

AXSync Warehouse Average Costing keeps an average cost for every product in every warehouse. Receipts, deliveries,
returns, inventory adjustments, scrap and transfers between warehouses update it automatically. Every change is
logged with the old and new cost. Reports show the value of each warehouse at any date. Cost adjustments can require
approval, freight on transfers between warehouses can be added to the receiving warehouse, and costs can be exported
and imported as a spreadsheet.

## 2. Product overview

| Area | What you get |
|---|---|
| Costing | Average cost, quantity and value per product and warehouse, updated by every done stock move |
| Product | Warehouse Costs tab on the product form |
| Purchasing | Warehouse field on requests for quotation and purchase order lines |
| Transfers | Transfers between warehouses carry the cost of the sending warehouse; transit transfers keep it |
| Landed costs | Transfer Landed Costs add freight and handling to the receiving warehouse |
| Adjustments | Cost Adjustments with optional approval, notifications and file import |
| Reports | Warehouse Costs, Cost Change History, Stock Valuation by Warehouse (view, PDF, Excel; summary, detailed, comparison), Costing Analysis charts |
| Accounting (Odoo 16 to 18) | Deliveries valued at warehouse cost, product cost kept at the average of all warehouses, adjustments and transfer landed costs posted |

## 3. Main benefits

- True margins per warehouse: goods sold from an expensive depot cost what they really cost there.
- Transparent: every cost change has its source document, quantities and reason.
- Controlled: cost corrections can wait for a manager, who is notified.
- Fast to set up: one setting, then rebuild from the current stock or the move history.
- Standard: purchase orders, receipts, deliveries and transfers are used exactly as before.

## 4. Complete feature list

1. Average cost per product and warehouse (and for internal locations outside any warehouse).
2. Automatic updates from receipts, deliveries, customer returns, inventory adjustments, scrap, manufacturing and
   other done moves.
3. Transfers between warehouses at the cost of the sending warehouse, directly or through a transit location.
4. Inventory adjustments that add stock at the cost of the warehouse.
5. Negative stock handled: the cost restarts from the next receipt.
6. Warehouse Costs tab on the product form.
7. Warehouse field on requests for quotation, which sets the receipt operation, and on order lines.
8. Cost Change History with old and new cost, quantity, value change, source, reason and user.
9. Cost Adjustments for one or many products and warehouses, with approval, activities and email notifications.
10. Import and export of warehouse costs as a spreadsheet (one column per warehouse), creating a cost adjustment.
11. Transfer Landed Costs split by quantity, value or equally.
12. Stock Valuation by Warehouse at any date: summary, detailed or warehouse comparison, on screen, PDF or Excel.
13. Costing Analysis: bar, line and pie charts and pivot tables of warehouse values.
14. Rebuild Warehouse Costs from the current stock or by replaying the move history.
15. Per-company activation and company rules.
16. On Odoo 16 to 18: outgoing moves valued at warehouse cost, product cost equal to the average of all
    warehouses, warehouse choice in the standard revaluation, landed costs and price corrections from vendor bills
    added to the warehouse that received the goods, journal entries for adjustments and transfer landed costs.

## 5. Detailed explanation of every feature

### 5.1 Warehouse costs

**What it does.** For each product and warehouse the module keeps the quantity, value and average cost.

- A receipt adds its quantity at its cost: value = old value + quantity x cost; average = value / quantity.
- A delivery, scrap or inventory loss removes quantity at the current average; the average does not change.
- A transfer removes quantity from the sending warehouse at its average and adds it to the receiving warehouse at
  that cost.
- If stock was negative, the next receipt sets the average to its own cost.

**Where.** Inventory > Reporting > Warehouse Costing > Warehouse Costs, and the Warehouse Costs tab of a product.

**How to configure.** Inventory > Configuration > Settings, Warehouse Costing: tick Warehouse Costing. Products must
be stored products; the module works best with categories using the Average Cost (AVCO) costing method.

**Result.** The list shows quantity, unit, average cost, company cost, the difference in percent and the value, with
totals. The history button opens the changes of that line.

**Example.** 400 bags of cement bought at 8.20 for Central and 250 at 9.10 for North Depot: Central 8.20, North 9.10.

**Common problems.** No line for a product: it has had no done move since costing was turned on; use Rebuild.

### 5.2 Where costs come from

- Receipts from vendors: the value Odoo gives the receipt (the purchase price in company currency).
- Customer returns: the value Odoo gives the return (the cost of the original delivery).
- Inventory adjustments that add stock: the average of the receiving warehouse (when it has one).
- Arrivals from a transit location: the cost the goods had when they left their warehouse.
- Moves inside one warehouse do not change its cost.

### 5.3 Purchasing for a warehouse

On a request for quotation, the Warehouse field (shown with multiple warehouses) chooses the warehouse that
receives the goods; it sets Deliver To to that warehouse's receipts. Order lines can show the warehouse as an
optional column. Validating the receipt updates that warehouse's cost.

### 5.4 Cost Change History

Inventory > Reporting > Warehouse Costing > Cost Change History lists every change: date, product, warehouse, type
(Opening Balance, Receipt, Customer Return, Delivery, Transfer In, Transfer Out, Inventory Adjustment, Production,
Landed Cost, Price Correction, Revaluation, Cost Adjustment), source document, quantity, unit cost, old cost, new
cost, value change, quantity after, reason and user. Filters: cost changed, receipts, deliveries, transfers,
adjustments, landed costs, date; group by warehouse, product, type or month. The form opens the source document.

### 5.5 Cost adjustments and approval

**Where.** Inventory > Operations > Cost Adjustments.

**How to use.** Create an adjustment, give a reason, add lines with product, warehouse and new cost. The current
quantity and cost and the value change are shown. Click Apply.

- Without approval (or for a warehouse costing manager) the costs change at once.
- With Approve Cost Adjustments in Settings, a request by a user goes To Approve; every warehouse costing manager
  gets an activity and a message. A manager clicks Approve (the cost changes, the requester is notified) or Reject.
  Rejected or cancelled adjustments can be set back to draft.

**Result.** The warehouse value becomes quantity x new cost; the history shows a Cost Adjustment line. On Odoo 16 to
18 with stock valued at warehouse cost, the value change is also posted (see 5.9).

**Common problems.** Applied adjustments cannot be deleted or cancelled; create a new one to correct.

### 5.6 Import and export of costs

Inventory > Reporting > Warehouse Costing > Import or Export Costs. Export Costs downloads a spreadsheet: Internal
Reference, Product, then one column per warehouse code with the current average cost. Change the costs and import
the file (XLSX or CSV with comma, semicolon or tab). Only changed costs become lines of a new cost adjustment, which
then follows the normal apply and approval flow. Unknown products or warehouse codes and invalid numbers are listed.

### 5.7 Transfer Landed Costs

**Where.** Inventory > Operations > Transfer Landed Costs (managers).

**How to use.** Choose the done transfers that moved goods between warehouses, add cost lines (for example truck
freight) with a split method: By quantity, By value or Equally. Compute shows the allocation per product and
receiving warehouse; Validate adds the costs to the value of those warehouses. On Odoo 16 to 18 with stock valued at
warehouse cost, a counterpart account is used for the journal entry.

**Example.** 150 bags of cement and 60 bars of rebar moved to South Depot with 420.00 freight by quantity and 60.00
loading equally.

### 5.8 Stock Valuation by Warehouse

Inventory > Reporting > Warehouse Costing > Stock Valuation by Warehouse. Choose the date, report type and optional
warehouses, categories and products, and whether to include products without stock.

- Summary by warehouse: products, quantity and value per warehouse.
- Detailed by product: warehouse, product, category, quantity, unit, average cost and value.
- Warehouse comparison: products in rows, warehouses in columns with their average cost.

View opens the result in Odoo (list or pivot), PDF prints it and Excel downloads it. Values at a past date come from
the cost history.

### 5.9 Valuing stock at warehouse cost (Odoo 16 to 18)

Settings > Value Stock at Warehouse Cost (shown on Odoo 16 to 18):

- Deliveries and other outgoing moves are valued at the average cost of the warehouse they leave, so cost of goods
  sold and stock valuation follow the warehouse.
- The product cost (standard price) is kept equal to the weighted average of all warehouses.
- Stock found by inventory adjustments comes in at the warehouse cost.
- Landed costs on receipts and price corrections from vendor bills are added to the warehouse that received the
  goods.
- The standard revaluation of a product offers a Warehouse; without one, the value is shared by quantity.
- Cost adjustments and transfer landed costs create a valuation layer and, for automated valuation, a journal entry
  between the category's stock valuation account and the Cost Adjustment Account (or the account chosen on the
  document).

### 5.10 Costing Analysis

Inventory > Reporting > Warehouse Costing > Costing Analysis opens a chart of stock value by warehouse. Switch to
line or pie charts, change measures, group by product category, or use the pivot view. The history also has a line
chart of value changes by month.

### 5.11 Rebuild Warehouse Costs

Settings > Rebuild Warehouse Costs (managers): deletes and recreates the costs of the company (or of chosen products).

- Start from the current stock: each warehouse starts with its current quantity at the current product cost (on
  Odoo 16 to 18, at the stock value divided by the quantity), so warehouse values add up to the stock valuation.
- Replay the stock move history: done moves are replayed by date to find the cost each warehouse had.

## 6. AXSync exclusive enhancements

- Rebuild by replaying the full move history, as well as from the current stock.
- Transit transfers keep the cost the goods had when leaving.
- Company cost and difference in percent next to each warehouse cost.
- Approval with activities and notifications for every manager, and notification of the requester.
- Spreadsheet import that only creates lines for changed costs, and reads XLSX without extra libraries.
- Warehouse comparison report on screen, in PDF and Excel.
- Valuation at any past date from the history.
- Negative stock handling.

## 7. System requirements

- Odoo 16, 17, 18, 19 or 20.
- Inventory, Purchase and stock accounting (installed automatically).
- Multiple warehouses (Inventory settings) to see warehouse fields.

## 8. Installation instructions

1. Copy the axs_warehouse_cost folder for your Odoo version into an addons path.
2. Restart Odoo, activate developer mode and click Update Apps List in Apps.
3. Search for AXSync Warehouse Average Costing and install it.
4. Turn on Warehouse Costing in Inventory > Configuration > Settings.

## 9. Step-by-step configuration

1. Inventory settings: turn on Storage Locations and Multi-Warehouses if not done.
2. Set the product categories to the Average Cost (AVCO) costing method (automated valuation if you use stock
   accounting).
3. Inventory settings, Warehouse Costing: tick Warehouse Costing.
4. On Odoo 16 to 18, tick Value Stock at Warehouse Cost to value deliveries at warehouse cost, and choose the
   Adjustment Account.
5. Tick Approve Cost Adjustments if cost changes need a manager.
6. Click Rebuild Warehouse Costs and choose Start from the current stock (recommended when stock already exists).
7. Give the Warehouse Costing: Manager rights to approvers (inventory administrators have them).

## 10. Complete user manual

**Buyer.** Choose the warehouse on the request for quotation; confirm and receive as usual.

**Warehouse staff.** Validate receipts, deliveries and transfers as usual. Request cost corrections in Cost
Adjustments.

**Cost controller.** Check Warehouse Costs and the history, approve adjustments, post transfer landed costs, print
the valuation and compare warehouses.

## 11. Administrator guide

- Warehouse Costing: User is given to inventory users: read costs and history, reports, request adjustments, import.
- Warehouse Costing: Manager is given to inventory administrators: approve, landed costs, rebuild.
- Costs and history can only be changed by the module (from stock moves, adjustments and landed costs).
- Sequences: Warehouse Cost Adjustment (WCA/) and Transfer Landed Cost (WLC/).
- Costing is turned on per company; records follow company rules.

## 12. Real-world usage examples

- A building materials distributor with a central warehouse and two depots supplied by different vendors.
- An importer whose port warehouse receives at landed cost and transfers to inland depots with trucking costs.
- A retailer whose branches buy locally at different prices.

## 13. Practical workflows

**Purchase to sale.** RFQ with the warehouse, receipt, delivery from that warehouse, invoice: cost of goods sold at
that warehouse's cost (Odoo 16 to 18 with valuation at warehouse cost).

**Replenish a depot.** Transfer from Central to the depot, then a transfer landed cost for the freight.

**Month end.** Stock Valuation by Warehouse at the last day of the month, Excel for the controller.

## 14. Security and permissions

| Role | Costs and history | Adjustments | Landed costs | Rebuild |
|---|---|---|---|---|
| Inventory user | Read | Request, apply when no approval is needed | Read | No |
| Inventory administrator | Read | Apply and approve | Create and post | Yes |

Costs and history cannot be edited by users; companies only see their own records.

## 15. Performance considerations

Measured with 200 products in 3 warehouses (single runs, the same scenario with costing off and on, Odoo 16, 18 and
20): validating three receipts of 600 lines took 2.9 to 6.0 s without and 3.1 to 6.3 s with the module; a delivery of
200 lines 0.6 to 1.0 s without and 0.8 to 1.3 s with it; a transfer of 200 lines between warehouses 0.5 to 1.0 s
without and 0.7 to 1.2 s with it. The valuation of 600 rows at a date took 93 to 192 ms and replaying 1,400 moves
3.4 to 5.3 s. Times depend on your server.

## 16. Troubleshooting

| Problem | Solution |
|---|---|
| No Warehouse Costs tab | Turn on Warehouse Costing for the company; the product must be stored |
| A product has no warehouse cost | It had no done move since costing started; use Rebuild Warehouse Costs |
| Warehouse field missing on the RFQ | Turn on Multi-Warehouses in Inventory settings |
| An adjustment stays To Approve | A warehouse costing manager must approve it |
| Posting an adjustment asks for an account | Set the Cost Adjustment Account in Settings (Odoo 16 to 18, automated valuation) |
| Import refuses the file | Use the exported layout: Internal Reference, Product, then warehouse codes |
| Landed cost finds nothing | The transfers must have moved goods between two warehouses |

## 17. Frequently asked questions

**Does it change how I receive and deliver?**
No. Use purchase orders, receipts, deliveries and transfers as usual.

**What is the product cost then?**
On Odoo 16 to 18 with valuation at warehouse cost, the average of all warehouses. Otherwise Odoo keeps its company
cost and the warehouse costs are shown next to it.

**Are journal entries affected?**
On Odoo 16 to 18 with Value Stock at Warehouse Cost, deliveries are valued at warehouse cost. On Odoo 19 and 20, Odoo
values stock per company and the warehouse costs are used for warehouse reporting and control.

**Can I start with existing stock?**
Yes. Rebuild from the current stock, or replay the history.

**What happens with transfers between warehouses?**
The goods arrive at the cost of the sending warehouse, also through a transit location.

**Can freight on a transfer be added?**
Yes, with Transfer Landed Costs.

**Can costs be changed by hand?**
Through Cost Adjustments, with optional approval; costs cannot be edited directly.

**Can I export costs to Excel?**
Yes, and import the edited file back as a cost adjustment.

**Does it work with several companies?**
Yes. Costing is turned on per company and records follow company rules.

**What about products using FIFO or standard cost?**
Warehouse costs are recorded for every stored product, but deliveries are valued at warehouse cost only for products
using the average cost method.

**Is negative stock supported?**
Yes. The next receipt sets the cost.

**Do I need extra Python libraries?**
No.

## 18. Supported versions

Odoo 16.0, 17.0, 18.0, 19.0 and 20.0, one branch per version.

## 19. Version-specific limitations

- Odoo 19 and 20 value stock with a new engine that keeps one cost per company: the warehouse costs are recorded,
  reported, adjusted and imported, but deliveries, journal entries and the product cost keep Odoo's company average.
  The Value Stock at Warehouse Cost setting is therefore shown on Odoo 16 to 18 only.
- On Odoo 19 and 20 the receipt cost is the value of the receipt when it is validated; landed costs added to a
  receipt later are not added to the warehouse cost (use a cost adjustment).
- The standard product revaluation exists on Odoo 16 to 18; on Odoo 19 and 20 use Cost Adjustments.

## 20. Technical information

Module axs_warehouse_cost, depends on stock_account and purchase_stock. See TECHNICAL.md.

## 21. Release notes

1.0.0: first release for Odoo 16 to 20.

## 22. Support

AXSync, hunain@axsync.com, https://axsync.com. Please include the Odoo version, the steps and a screenshot.
