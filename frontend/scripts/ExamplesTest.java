// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors
package examples;

import com.intuit.karate.Results;
import com.intuit.karate.Runner;
import static org.junit.jupiter.api.Assertions.assertEquals;
import org.junit.jupiter.api.Test;

class ExamplesTest {

    @Test
    void testSequentialChromeCdp() {
        // Un solo navegador Chrome CDP compartido (127.0.0.1:9222) requiere 1 hilo
        // para evitar colisiones de cookies/sesión entre features UI.
        Results results = Runner.path("classpath:examples").parallel(1);
        assertEquals(0, results.getFailCount(), results.getErrorMessages());
    }
}
