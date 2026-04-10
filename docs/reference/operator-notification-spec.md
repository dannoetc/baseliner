# Operator Notification Specification v1.0

## 1. Visual Language: "The Instrument Feed"
To maintain brand consistency with the Baseliner Dashboard, notifications must feel like high-signal diagnostic entries rather than social alerts.

### 1.1 The Notification Hub (Header)
*   **The Bubble**: A standard Mantine Indicator showing the **Total Count** of unread items.
*   **The Tone**: Use `red.8` (War-Room Red) for the background color of the bubble to indicate a prioritized "System Interrupt."
*   **Typography**: Bold, tabular numbers (IBM Plex Mono) inside the bubble for legibility.

### 1.2 The Notification Item (Dropdown)
*   **The Highlight**: Every **Unread** item features a **Dark L-Bracket Rim Highlight** on the bottom and left edges.
    *   **Style**: Match the `commandDock` L-bracket from the Dashboard.
    *   **Color**: `var(--mantine-color-gray-6)` with a subtle inner glow.
    *   **Geometry**: Follows the card's rounding (`border-radius: 8px`).
*   **The Background**: 
    *   **Unread**: `rgba(125, 148, 95, 0.08)` (Faint olive tint) to separate it from the dropdown surface.
    *   **Read**: Transparent background with 60% opacity on text.
*   **Metadata**:
    *   **Timestamp**: Right-aligned, formatted as `HH:mm` using IBM Plex Mono.
    *   **Level Label**: Small uppercase tag (e.g., `[ CRITICAL ]`) in semantic colors.

## 2. Dynamic Behavior: "The Responsive Bubble"
To solve the "Stuck Bubble" bug while server-side persistence is in development:

### 2.1 Mark as Read (Session-Level)
*   **Trigger**: Clicking a notification item.
*   **UI Update**: 
    1.  The item’s L-bracket highlight immediately vanishes.
    2.  The text opacity drops to 60%.
    3.  The bubble count in the header decrements by 1.
*   **Persistence**: For the current session, this item remains "Read" even if the feed refreshes.

### 2.2 Global Actions
*   **Dismiss All**: A text button at the bottom of the dropdown (`[ ACKNOWLEDGE ALL ]`).
*   **Effect**: Zeroes out the bubble and clears all highlights until new telemetry arrives.

## 3. Implementation Checklist
- [ ] Add `baseliner.notifications.readIds` to LocalStorage.
- [ ] Refactor `Shell.tsx` to filter `unreadNotifications` count against `readIds`.
- [ ] Update `Shell.tsx` CSS to implement the rounded gray L-bracket for items.
- [ ] Ensure `IBM Plex Mono` is applied to all timestamps.
