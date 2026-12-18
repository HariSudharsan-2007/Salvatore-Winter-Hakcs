import { useState } from "react";
import { Link } from "react-router-dom";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface RoomProfileSummary {
  id: string;
  name: string;
  heatingType: string;
}

export interface RoomsPageProps {
  lang?: LanguageCode;
  initialRooms?: RoomProfileSummary[];
  onCreateRoom?: (room: Omit<RoomProfileSummary, "id">) => Promise<RoomProfileSummary> | RoomProfileSummary | void;
}

const DEFAULT_ROOMS: RoomProfileSummary[] = [];

export function RoomsPage({ lang = "en", initialRooms = DEFAULT_ROOMS, onCreateRoom }: RoomsPageProps) {
  const [rooms, setRooms] = useState<RoomProfileSummary[]>(initialRooms);
  const [name, setName] = useState("");
  const [heatingType, setHeatingType] = useState("Electric heater");
  const [saving, setSaving] = useState(false);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || saving) return;
    setSaving(true);
    try {
      const created = onCreateRoom
        ? await onCreateRoom({ name: trimmed, heatingType })
        : undefined;
      const newRoom: RoomProfileSummary = created ?? {
        id: `room-${Date.now()}`,
        name: trimmed,
        heatingType,
      };
      setRooms((prev) => [...prev, newRoom]);
      setName("");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{getText("TXT_NAV_ROOMS", lang)}</h1>
        <p className="bk-page-subtitle">
          Save room details so future checks and NightWatch sessions know your heating setup.
        </p>
      </div>

      <form onSubmit={(e) => void handleAdd(e)} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <label htmlFor="room-name" style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600 }}>
          Room name
          <input
            id="room-name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Bedroom, Bathroom"
            style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
          />
        </label>

        <label htmlFor="room-heating" style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600 }}>
          Heating appliance
          <select
            id="room-heating"
            value={heatingType}
            onChange={(e) => setHeatingType(e.target.value)}
            style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
          >
            <option value="Electric heater">Electric heater</option>
            <option value="Angithi / wood fire">Angithi / wood fire</option>
            <option value="Kerosene / gas heater">Kerosene / gas heater</option>
            <option value="Gas geyser (bathroom)">Gas geyser (bathroom)</option>
          </select>
        </label>

        <button
          type="submit"
          disabled={!name.trim() || saving}
          style={{
            minHeight: "48px",
            borderRadius: "0.6rem",
            border: "none",
            backgroundColor: name.trim() ? "#1d4ed8" : "#94a3b8",
            color: "#ffffff",
            fontSize: "1rem",
            fontWeight: 700,
            cursor: !name.trim() || saving ? "not-allowed" : "pointer",
          }}
        >
          {saving ? "Saving..." : "Add room"}
        </button>
      </form>

      {rooms.length === 0 ? (
        <p style={{ margin: 0, color: "#475569", fontSize: "0.95rem" }}>
          No rooms saved yet.
        </p>
      ) : (
        <ul style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          {rooms.map((room) => (
            <li
              key={room.id}
              style={{
                padding: "0.75rem 1rem",
                borderRadius: "0.5rem",
                border: "1px solid #cbd5e1",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
              }}
            >
              <div>
                <strong>{room.name}</strong>
                <div style={{ fontSize: "0.85rem", color: "#64748b" }}>{room.heatingType}</div>
              </div>
              <Link to={`/rooms/${encodeURIComponent(room.id)}`} style={{ fontWeight: 600 }}>
                Open
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}