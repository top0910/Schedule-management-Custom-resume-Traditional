import React from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";
import { getAssigneeColor } from "../util"

const allowedProfiles = [
  "Damian Franciszek Pospiech",
  "Marcin Karol Kotlinski",
  "Tomasz Lee",
  "Rei Taro",
  "Grzegorz Jacek Zbiec",
  "Sebastian Lukasz Nowak",
  "Andrzej Ito",
  "Daniel He",
  "Patryk Zaslawski",
  "Mariusz Jan Skobel",
];

export default function InterviewStatsModal({ open, onClose, rows }) {
  if (!open) return null;

  // === Data preparation ===
  const perProfile = {};
  const perAssignee = {};
  const perStepCount = {};

  rows.forEach((r) => {
    const profile = r.profile_name || "N/A";
    const assignee = r.assignee?.trim() || "";
    const uniqueSteps = new Set(
      [...(r.previous_steps || []), r.interview_stage].filter(Boolean)
    ).size;

    // Count per profile
    perProfile[profile] = (perProfile[profile] || 0) + 1;

    // Count per assignee (skip empty)
    if (assignee) perAssignee[assignee] = (perAssignee[assignee] || 0) + 1;

    // Count by number of unique steps
    const key = uniqueSteps > 0 ? `${uniqueSteps} step${uniqueSteps > 1 ? "s" : ""}` : "No steps";
    perStepCount[key] = (perStepCount[key] || 0) + 1;
  });

    const dataProfile = allowedProfiles.map((fullName) => {
        const firstName = fullName.split(" ")[0]; // take first part
        return {
            name: firstName,
            fullName, // keep full for tooltips etc.
            count: perProfile[fullName] || 0,
            fill: getAssigneeColor(fullName),
        };
    });

  const dataAssignee = Object.entries(perAssignee).map(([name, count]) => ({
    name,
    count,
    fill: getAssigneeColor(name),
  }));

    // Group data by number of unique steps and assignee
    const stepAssigneeMap = {};
    for (const r of rows) {
    const steps = Array.isArray(r.previous_steps)
        ? new Set(r.previous_steps.filter((s) => !!s && s.trim()))
        : new Set();
    if (r.interview_stage) steps.add(r.interview_stage);
    const stepCount = `${steps.size || 1} step${steps.size > 1 ? "s" : ""}`;
    const assignee = r.assignee?.trim() || "N/A";

    if (!stepAssigneeMap[stepCount]) stepAssigneeMap[stepCount] = {};
    stepAssigneeMap[stepCount][assignee] =
        (stepAssigneeMap[stepCount][assignee] || 0) + 1;
    }

    // Convert to recharts data
    const assigneeList = [
    ...new Set(rows.map((r) => r.assignee?.trim()).filter((a) => a && a !== "N/A")),
    ];
    const dataSteps = Object.entries(stepAssigneeMap).map(([step, counts]) => {
    const entry = { steps: step };
    for (const assignee of assigneeList) {
        entry[assignee] = counts[assignee] || 0;
    }
    return entry;
    });

    dataSteps.sort((a, b) => {
        const numA = parseInt(a.steps);
        const numB = parseInt(b.steps);
        return numA - numB;
    });

  // === Render modal ===
  return (
    <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4">
      <div className="bg-white dark:bg-gray-800 rounded-lg shadow-lg w-[90%] max-w-6xl p-6 overflow-y-auto">
        {/* Header */}
        <div className="flex justify-between items-center mb-4">
          <h3 className="text-2xl font-semibold text-indigo-600">
            📊 Interview Statistics
          </h3>
          <button
            onClick={onClose}
            className="text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white text-xl"
          >
            ✖
          </button>
        </div>

        {/* Top row — full width */}
        <div className="bg-gray-50 dark:bg-gray-700 rounded-lg p-4 mb-6">
          <h4 className="text-lg font-semibold mb-2 text-gray-800 dark:text-gray-100">
            Interviews per Profile
          </h4>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={dataProfile}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Legend />
              <Bar dataKey="count" fill="#6366F1" />
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Bottom row — 2 charts side-by-side */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Left: Interviews per Assignee */}
          <div className="bg-gray-50 dark:bg-gray-700 rounded-lg p-4">
            <h4 className="text-lg font-semibold mb-2 text-gray-800 dark:text-gray-100">
              Interviews per Assignee
            </h4>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={dataAssignee}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Legend />
                <Bar dataKey="count" fill="#10B981" />
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Right: Interviews by Unique Steps */}
            <div className="bg-gray-50 dark:bg-gray-700 rounded-lg p-4">
                <h4 className="text-lg font-semibold mb-2 text-gray-800 dark:text-gray-100">
                    Interviews by Number of Unique Steps
                </h4>
                <ResponsiveContainer width="100%" height={300}>
                    <BarChart data={dataSteps}>
                        <CartesianGrid strokeDasharray="3 3" />
                        <XAxis dataKey="steps" />
                        <YAxis allowDecimals={false} />
                        <Tooltip />
                        <Legend />
                        {assigneeList.map((assignee) => (
                        <Bar
                            key={assignee}
                            dataKey={assignee}
                            stackId="a"
                            fill={getAssigneeColor(assignee)}
                            radius={[4, 4, 0, 0]}
                        />
                        ))}
                    </BarChart>
                </ResponsiveContainer>
            </div>
        </div>
      </div>
    </div>
  );
}
