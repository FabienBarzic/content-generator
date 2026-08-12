"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  type TopicFormValues,
  TopicFormDialog,
} from "@/components/topic-form-dialog";
import { editorialTopicsApi } from "@/lib/api/editorial-topics";
import type { Topic, TopicStatus } from "@/lib/api/editorial-topics";
import { topicStatusMeta } from "@/lib/status";

const TABS: { value: TopicStatus | "all"; label: string }[] = [
  { value: "all", label: "Tous" },
  { value: "a_traiter", label: "À traiter" },
  { value: "planifie", label: "Planifié" },
  { value: "traite", label: "Traité" },
];

export default function EditorialCalendarPage() {
  const [tab, setTab] = useState<TopicStatus | "all">("all");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingTopic, setEditingTopic] = useState<Topic | undefined>();
  const queryClient = useQueryClient();

  const topics = useQuery({
    queryKey: ["editorial-topics", tab],
    queryFn: () =>
      editorialTopicsApi.list(tab === "all" ? undefined : { status: tab }),
  });

  function invalidate() {
    return queryClient.invalidateQueries({ queryKey: ["editorial-topics"] });
  }

  const createTopic = useMutation({
    mutationFn: (values: TopicFormValues) =>
      editorialTopicsApi.create({
        angle_label: values.angleLabel,
        weight: values.weight,
      }),
    onSuccess: async () => {
      await invalidate();
      setDialogOpen(false);
    },
  });

  const updateTopic = useMutation({
    mutationFn: (values: TopicFormValues) =>
      editorialTopicsApi.update(editingTopic!.id, {
        angle_label: values.angleLabel,
        weight: values.weight,
        status: values.status,
      }),
    onSuccess: async () => {
      await invalidate();
      setDialogOpen(false);
      setEditingTopic(undefined);
    },
  });

  const removeTopic = useMutation({
    mutationFn: editorialTopicsApi.remove,
    onSuccess: invalidate,
  });

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Calendrier éditorial</h1>
        <Button
          className="gap-1.5"
          onClick={() => {
            setEditingTopic(undefined);
            setDialogOpen(true);
          }}
        >
          <Plus className="size-4" />
          Nouveau sujet
        </Button>
      </div>

      <Tabs
        value={tab}
        onValueChange={(value) => setTab(value as TopicStatus | "all")}
      >
        <TabsList>
          {TABS.map((t) => (
            <TabsTrigger key={t.value} value={t.value}>
              {t.label}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      {topics.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : topics.data?.length === 0 ? (
        <EmptyState
          title="Aucun sujet"
          description="Ajoutez un sujet éditorial ou attendez la prochaine proposition automatique."
        />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Angle</TableHead>
              <TableHead>Poids</TableHead>
              <TableHead>Statut</TableHead>
              <TableHead>Dernière utilisation</TableHead>
              <TableHead className="w-24" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {topics.data?.map((topic) => (
              <TableRow
                key={topic.id}
                className="cursor-pointer"
                onClick={() => {
                  setEditingTopic(topic);
                  setDialogOpen(true);
                }}
              >
                <TableCell className="font-medium">
                  {topic.angle_label}
                </TableCell>
                <TableCell>{Number(topic.weight).toFixed(1)}</TableCell>
                <TableCell>
                  <StatusBadge {...topicStatusMeta(topic.status)} />
                </TableCell>
                <TableCell className="text-muted-foreground">
                  {topic.last_used_at
                    ? new Date(topic.last_used_at).toLocaleDateString("fr-FR")
                    : "—"}
                </TableCell>
                <TableCell>
                  {topic.status === "a_traiter" && (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label="Supprimer"
                      onClick={(event) => {
                        event.stopPropagation();
                        removeTopic.mutate(topic.id);
                      }}
                    >
                      <Trash2 className="size-4" />
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <TopicFormDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        topic={editingTopic}
        isPending={createTopic.isPending || updateTopic.isPending}
        error={createTopic.error ?? updateTopic.error}
        onSubmit={(values) =>
          editingTopic ? updateTopic.mutate(values) : createTopic.mutate(values)
        }
      />
    </div>
  );
}
