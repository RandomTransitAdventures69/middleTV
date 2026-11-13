import pygame
import time


pygame.init()
pygame.joystick.init()


print("================================")
print(" MiddleTV Controller Tester")
print("================================")
print()


count = pygame.joystick.get_count()


if count == 0:

    print("No controller detected. Is bluetooth enabled?")
    print()
    print("Connect your red/white controller(s) and")
    print("run this program again.")

    pygame.quit()
    raise SystemExit


print(
    f"Found {count} controller(s)."
)

print()


for i in range(count):

    controller = pygame.joystick.Joystick(i)
    controller.init()

    print(
        f"[{i}] {controller.get_name()}"
    )


controller = pygame.joystick.Joystick(0)
controller.init()


print()
print(
    "Using:",
    controller.get_name()
)

print()
print("do NOT redeem")
print("verity")
print()


try:

    while True:

        for event in pygame.event.get():

            # -------------------------
            # Buttons
            # -------------------------

            if event.type == pygame.JOYBUTTONDOWN:

                print(
                    f"the button known as {event.button} has been pressed"
                )


            if event.type == pygame.JOYBUTTONUP:

                print(
                    f"the button known as {event.button} has been released"
                )


            # -------------------------
            # D-pad
            # -------------------------

            if event.type == pygame.JOYHATMOTION:

                x, y = event.value

                if x == -1:

                    print("left")


                elif x == 1:

                    print("right")


                if y == -1:

                    print("down")


                elif y == 1:

                    print("up no, not the movie")


                if x == 0 and y == 0:

                    print("and center!")


            # -------------------------
            # Analog sticks / triggers
            # -------------------------

            if event.type == pygame.JOYAXISMOTION:

                # Ignore tiny stick noise

                if abs(event.value) < 0.15:

                    continue


                print(
                    f"AXIS {event.axis}: "
                    f"{event.value:+.2f}"
                )


            # -------------------------
            # Controller connected
            # -------------------------

            if event.type == pygame.JOYDEVICEADDED:

                print(
                    "your controller connected"
                )


            # -------------------------
            # Controller disconnected
            # -------------------------

            if event.type == pygame.JOYDEVICEREMOVED:

                print(
                    "oh fuck! your controller disconnected"
                )


        time.sleep(0.01)


except KeyboardInterrupt:

    print()
    print("come again")


finally:

    controller.quit()

    pygame.joystick.quit()

    pygame.quit()

