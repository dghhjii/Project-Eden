import type { InventoryItemState } from "../types";
import "./InventoryPanel.css";

interface InventoryPanelProps {
  inventory: InventoryItemState[] | null | undefined;
}

/**
 * Read-only view of the inventory already present in the current WorldState.
 * This component deliberately does not infer, group, or synthesize items.
 */
export function InventoryPanel({ inventory }: InventoryPanelProps) {
  const items = inventory ?? [];

  return (
    <section className="inventory-panel" aria-labelledby="inventory-panel-title">
      <header className="inventory-panel__header">
        <div>
          <span className="inventory-panel__eyebrow">WORLD STATUS</span>
          <h2 id="inventory-panel-title">物品库存</h2>
        </div>
        <span className="inventory-panel__count" aria-label={`共 ${items.length} 件物品`}>
          {items.length} 件
        </span>
      </header>

      {items.length === 0 ? (
        <p className="inventory-panel__empty" role="status">
          当前没有物品
        </p>
      ) : (
        <ul className="inventory-panel__list">
          {items.map((item) => (
            <li className="inventory-panel__item" key={item.item_id}>
              <div className="inventory-panel__item-copy">
                <h3>{item.name}</h3>
                <p>{item.description || "暂无描述"}</p>
              </div>
              <span className="inventory-panel__quantity" aria-label={`数量 ${item.quantity}`}>
                ×{item.quantity}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default InventoryPanel;
