import { useEffect, useState } from "react";
import { Alert, Button, Group, Modal, Stack, Text, TextInput } from "@mantine/core";

type ConfirmDangerModalProps = {
  opened: boolean;
  title: string;
  description?: string;
  confirmValue: string;
  confirmLabel?: string;
  confirmPlaceholder?: string;
  confirmButtonLabel?: string;
  loading?: boolean;
  onClose: () => void;
  onConfirm: () => void;
};

export default function ConfirmDangerModal({
  opened,
  title,
  description,
  confirmValue,
  confirmLabel = "Type to confirm",
  confirmPlaceholder,
  confirmButtonLabel = "Confirm",
  loading = false,
  onClose,
  onConfirm,
}: ConfirmDangerModalProps) {
  const [value, setValue] = useState("");

  useEffect(() => {
    if (opened) {
      setValue("");
    }
  }, [opened]);

  const matches = value.trim() === confirmValue.trim();

  return (
    <Modal opened={opened} onClose={onClose} title={title} centered>
      <Stack gap="sm">
        <Alert color="red" title="Destructive action">
          <Text size="sm">
            This action cannot be easily undone. Please confirm explicitly.
          </Text>
        </Alert>

        {description ? <Text size="sm">{description}</Text> : null}

        <TextInput
          label={confirmLabel}
          placeholder={confirmPlaceholder ?? confirmValue}
          value={value}
          onChange={(e) => setValue(e.currentTarget.value)}
        />

        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button color="red" onClick={onConfirm} disabled={!matches || loading}>
            {confirmButtonLabel}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
