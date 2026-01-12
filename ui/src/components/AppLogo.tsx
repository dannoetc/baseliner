import { Group, Image } from '@mantine/core';

type AppLogoProps = {
    collapsed?: boolean;
    markH?: number;
    wordmarkH?: number;
};

export function AppLogo({ collapsed = false, markH = 34, wordmarkH = 22, }: AppLogoProps) {
    return (
        <Group gap={6} wrap="nowrap" style={{ minWidth: 0, justifyContent: collapsed ? 'center' : 'flex-start', alignItems: 'center', }}>
            <Image
                src={new URL('../assets/Favicon.svg', import.meta.url).toString()}
                alt="Baseliner"
                width="auto"
                height={markH}
                fit="contain"
            />

            {!collapsed && (
                <Image
                    src={new URL('../assets/Wordmark logo.svg', import.meta.url).toString()}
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