// Your day as the server keeps it (app/cloud/dayplan.py).
export interface PlanItem { id: string; title: string; minutes: number; at: number; kind: "focus" | "move" | "people" | "light"; state: "open" | "done" | "moved"; fixed: boolean; must: boolean; habit?: string | null; piece?: [number, number] | null }
export interface PlanDay { day: string; planned: boolean; chill: boolean; items: PlanItem[]; events: { title: string; at: number; until: number }[] }
/** Something that you do every day, or on certain days (app/cloud/habits.py). `at`: minutes since midnight. `days`: 0 is Monday. */
export interface Habit { id: string; title: string; minutes: number; at: number | null; days: number[]; when: string; streak: number; week: { day: string; on: boolean; done: boolean }[] }
export interface PlanState {
  today: PlanDay; tomorrow: PlanDay; now: number;
  /** what stayed open and comes along into the next plan */
  open: string[];
  todo: { id: string; title: string; due: string; planned: boolean }[];
  week: { day: string; planned: boolean; chill: boolean; done: number; all: number }[];
  goal: { text: string; week: string; done: boolean | null } | null;
  habits?: Habit[];
  said?: string;
}
/** On the Mac: `on` false without a server, or with one from before; `away`: the server does not answer now. */
export type PlanHere = { on: false; why?: string } | (PlanState & { on: true; away: boolean });
export type PlanAct = (op: string, more?: Record<string, unknown>) => Promise<PlanState>;
