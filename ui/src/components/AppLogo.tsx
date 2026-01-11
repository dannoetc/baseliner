import { Group, Image } from '@mantine/core';

type AppLogoProps = {
    collapsed?: boolean;
    markH?: number;
    wordmarkH?: number;
};

export function AppLogo({ collapsed = false, markH = 22, wordmarkH = 16, }: AppLogoProps) {
    return (
        <Group gap={10} wrap="nowrap" style={{ minWidth: 0, justifyContent: collapsed ? 'center' : 'flex-start' }}>
            <Image
                src={new URL('../assets/Favicon.svg', import.meta.url).toString()}
                alt="Baseliner"
                width="auto"
                height={markH}
                fit="contain"
            />

            {!collapsed && (
                <Image
                    src={new URL('../assets/UI Logo.svg', import.meta.url).toString()}
                    alt="Baseliner"
                    width="auto"
                    height={wordmarkH}
                    fit="contain"
                    style={{ maxWidth: 160 }}
                />
            )}
        </Group>
    );
}