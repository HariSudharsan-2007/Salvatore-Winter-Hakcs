import { useState } from "react";
import { getText } from "../lib/textlib";
import type { LanguageCode } from "../types/api";

export interface EmergencyContact {
  id: string;
  name: string;
  phone: string;
}

export interface PeoplePageProps {
  lang?: LanguageCode;
  initialContacts?: EmergencyContact[];
  onAddContact?: (contact: Omit<EmergencyContact, "id">) => Promise<EmergencyContact> | EmergencyContact | void;
}

const DEFAULT_CONTACTS: EmergencyContact[] = [];

export function PeoplePage({
  lang = "en",
  initialContacts = DEFAULT_CONTACTS,
  onAddContact,
}: PeoplePageProps) {
  const [contacts, setContacts] = useState<EmergencyContact[]>(initialContacts);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [saving, setSaving] = useState(false);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedName = name.trim();
    const trimmedPhone = phone.trim();
    if (!trimmedName || !trimmedPhone || saving) return;
    setSaving(true);
    try {
      const created = onAddContact
        ? await onAddContact({ name: trimmedName, phone: trimmedPhone })
        : undefined;
      setContacts((prev) => [
        ...prev,
        created ?? { id: `c-${Date.now()}`, name: trimmedName, phone: trimmedPhone },
      ]);
      setName("");
      setPhone("");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="bk-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div>
        <h1 className="bk-page-title">{getText("TXT_NAV_PEOPLE", lang)}</h1>
        <p className="bk-page-subtitle">
          Add trusted people who can receive a rescue link if you miss NightWatch check-ins.
        </p>
      </div>

      <p style={{ margin: 0, fontSize: "0.85rem", color: "#475569" }}>
        {getText("TXT_PUSH_LIMITS", lang)}
      </p>

      <form onSubmit={(e) => void handleAdd(e)} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        <label htmlFor="contact-name" style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600 }}>
          Contact name
          <input
            id="contact-name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Neighbor or family member"
            style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
          />
        </label>

        <label htmlFor="contact-phone" style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600 }}>
          Phone number
          <input
            id="contact-phone"
            type="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="+91..."
            style={{ padding: "0.6rem", borderRadius: "0.5rem", border: "1px solid #cbd5e1", fontSize: "1rem" }}
          />
        </label>

        <button
          type="submit"
          disabled={!name.trim() || !phone.trim() || saving}
          style={{
            minHeight: "48px",
            borderRadius: "0.6rem",
            border: "none",
            backgroundColor: name.trim() && phone.trim() ? "#1d4ed8" : "#94a3b8",
            color: "#ffffff",
            fontSize: "1rem",
            fontWeight: 700,
            cursor: !name.trim() || !phone.trim() || saving ? "not-allowed" : "pointer",
          }}
        >
          {saving ? "Adding..." : "Add contact"}
        </button>
      </form>

      {contacts.length === 0 ? (
        <p style={{ margin: 0, color: "#475569", fontSize: "0.95rem" }}>
          No emergency contacts added yet.
        </p>
      ) : (
        <ul style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          {contacts.map((contact) => (
            <li
              key={contact.id}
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
                <strong>{contact.name}</strong>
                <div style={{ fontSize: "0.85rem", color: "#64748b" }}>{contact.phone}</div>
              </div>
              <a href={`tel:${contact.phone}`} style={{ fontWeight: 600 }}>
                Call
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}