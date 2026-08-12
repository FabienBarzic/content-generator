"use client";

import { useState } from "react";

import { FormError } from "@/components/form-error";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Topic, TopicStatus } from "@/lib/api/editorial-topics";
import { topicStatusMeta } from "@/lib/status";

const STATUS_OPTIONS: TopicStatus[] = ["a_traiter", "planifie", "traite"];

export interface TopicFormValues {
  angleLabel: string;
  weight: string;
  status: TopicStatus;
}

/**
 * Formulaire de création/édition d'un sujet éditorial, en boîte de dialogue
 * — un seul composant pour les deux usages plutôt qu'un écran par mode
 * (`17-pratiques-ingenierie.md#composants-pour-eviter-la-duplication-de-comportement`).
 */
export function TopicFormDialog({
  open,
  onOpenChange,
  topic,
  onSubmit,
  isPending,
  error,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  topic?: Topic;
  onSubmit: (values: TopicFormValues) => void;
  isPending: boolean;
  error: unknown;
}) {
  const [angleLabel, setAngleLabel] = useState(topic?.angle_label ?? "");
  const [weight, setWeight] = useState(topic?.weight ?? "1.0");
  const [status, setStatus] = useState<TopicStatus>(
    topic?.status ?? "a_traiter",
  );

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) {
          setAngleLabel(topic?.angle_label ?? "");
          setWeight(topic?.weight ?? "1.0");
          setStatus(topic?.status ?? "a_traiter");
        }
        onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {topic ? "Modifier le sujet" : "Nouveau sujet éditorial"}
          </DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            onSubmit({ angleLabel, weight, status });
          }}
        >
          <FormError error={error} />
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="angle-label">Angle</Label>
            <Input
              id="angle-label"
              required
              value={angleLabel}
              onChange={(event) => setAngleLabel(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="weight">Poids</Label>
            <Input
              id="weight"
              type="number"
              min={0}
              max={1000}
              step="0.1"
              value={weight}
              onChange={(event) => setWeight(event.target.value)}
            />
          </div>
          {topic && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="status">Statut</Label>
              <Select
                value={status}
                onValueChange={(value) => setStatus(value as TopicStatus)}
              >
                <SelectTrigger id="status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {STATUS_OPTIONS.map((option) => (
                    <SelectItem key={option} value={option}>
                      {topicStatusMeta(option).label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          <DialogFooter>
            <Button type="submit" disabled={isPending}>
              {isPending ? "Enregistrement…" : "Enregistrer"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
