#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_LINE 1024

int main(int argc, char **argv) {

    if (argc != 3) {
        fprintf(stderr, "usage: %s <inputfilename> <outputfilename>\n", argv[0]);
        return 1;
    }

    // Foot length in metres
    double size = 25.5 / 100.0;

    // RIGHT foot sensor positions (metres), y measured from toe tip
    // f0 = FSR1 = HEEL
    // f1 = FSR2 = OUTSIDE_BALL (lateral metatarsal head)
    // f2 = FSR3 = TOE           <-- NOTE: right foot FSR order differs from left
    // f3 = FSR4 = INSIDE_BALL  (medial metatarsal head)
    //
    // x: positive = lateral (outer edge), negative = medial (arch side)  [mirror of left]
    // y: 0 = toe tip, size = heel
    double x0 =  0.000,          y0 = size - (2.5 / 100.0);  // HEEL:         y = 23.0 cm from toe
    double x1 =  (2.3 / 100.0),  y1 = 9.0  / 100.0;          // OUTSIDE_BALL: y =  9.0 cm from toe, lateral
    double x2 =  0.000,          y2 = 3.5  / 100.0;          // TOE:          y =  3.5 cm from toe
    double x3 = -(2.3 / 100.0),  y3 = 9.0  / 100.0;          // INSIDE_BALL:  y =  9.0 cm from toe, medial

    FILE *inputFile = fopen(argv[1], "r");
    if (inputFile == NULL) {
        fprintf(stderr, "Error opening input file: %s\n", argv[1]);
        return 1;
    }

    FILE *outputFile = fopen(argv[2], "w");
    if (outputFile == NULL) {
        fprintf(stderr, "Error creating output file: %s\n", argv[2]);
        fclose(inputFile);
        return 1;
    }

    fprintf(outputFile, "Time,COPx,COPy,COP\n");

    char line[MAX_LINE];
    int first_line = 1;

    while (fgets(line, sizeof(line), inputFile)) {
        line[strcspn(line, "\r\n")] = 0;
        if (strlen(line) == 0) { continue; }

        // Skip header row (starts with non-digit)
        if (first_line) {
            first_line = 0;
            if (line[0] < '0' || line[0] > '9') { continue; }
        }

        double time, f0, f1, f2, f3;

        // Synced file format: SYNC_TIME_SEC, original_Time(skipped), FSR1, FSR2, FSR3, FSR4
        int parsed = sscanf(line, "%lf,%*[^,],%lf,%lf,%lf,%lf",
                            &time, &f0, &f1, &f2, &f3);

        // Need time + at least 3 FSR values
        if (parsed < 4) { continue; }
        if (parsed < 5) { f3 = 0.0; }

        // Per-sensor calibration: force (lb) = slope * raw_reading + intercept
        // Derived from two-point linear fit through calibration measurements.
        // Negative results are clamped to zero (sensor noise / below range).
        //
        // FSR1 — HEEL
        double f0c = (0.007042 * f0) + 0.810;
        if (f0c < 0.0) f0c = 0.0;

        // FSR2 — OUTSIDE_BALL (lateral)
        double f1c = (0.004950 * f1) - 0.965;
        if (f1c < 0.0) f1c = 0.0;

        // FSR3 — TOE
        double f2c = (0.010870 * f2) - 3.696;
        if (f2c < 0.0) f2c = 0.0;

        // FSR4 — INSIDE_BALL (medial)
        double f3c = (0.017857 * f3) - 4.643;
        if (f3c < 0.0) f3c = 0.0;

        // Zero out sensors that read zero raw (no contact)
        if (f0 == 0.0) { f0c = 0.0; }
        if (f1 == 0.0) { f1c = 0.0; }
        if (f2 == 0.0) { f2c = 0.0; }
        if (f3 == 0.0) { f3c = 0.0; }

        double F = f0c + f1c + f2c + f3c;
        if (F == 0.0) { continue; }

        double COPx = (f0c*x0 + f1c*x1 + f2c*x2 + f3c*x3) / F;
        double COPy = (f0c*y0 + f1c*y1 + f2c*y2 + f3c*y3) / F;

        // Normalised COP: 0.0 = heel, 1.0 = toe
        double COP = COPy / size;
        if (COP < 0.0) COP = 0.0;
        if (COP > 1.0) COP = 1.0;

        fprintf(outputFile, "%.4f,%.4f,%.4f,%.4f\n", time, COPx, COPy, COP);
    }

    fclose(inputFile);
    fclose(outputFile);
    printf("Successfully created: %s\n", argv[2]);
    return 0;
}