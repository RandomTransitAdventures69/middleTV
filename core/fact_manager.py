import json
import os
import random

from pathlib import Path


class FactManager:

    def __init__(self):

        self.base = (
            Path(__file__)
            .resolve()
            .parent.parent
        )

        self.config_file = (
            self.base
            / "config"
            / "facts.json"
        )

        self.config_file.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.data = self.load()


    def load(self):

        if not self.config_file.exists():

            data = {
                "facts": []
            }

            self.save(data)

            return data


        try:

            with open(
                self.config_file,
                "r"
            ) as f:

                data = json.load(f)
                if not isinstance(data, dict) or not isinstance(data.get("facts", []), list):
                    return {"facts": []}
                return data

        except (
            json.JSONDecodeError,
            OSError
        ):

            return {
                "facts": []
            }


    def save(self, data=None):

        if data is not None:

            self.data = data


        path = Path(self.config_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        try:
            with open(
                temporary,
                "w",
                encoding="utf-8"
            ) as f:

                json.dump(
                    self.data,
                    f,
                    indent=4
                )
            os.replace(temporary, path)
        except OSError:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise


    def get_random_fact(self):

        facts = self.data.get(
            "facts",
            []
        )


        available = [
            fact
            for fact in facts
            if isinstance(fact, dict)
            and fact.get(
                "enabled",
                True
            )
            and isinstance(fact.get("text", ""), str)
            and fact.get(
                "text",
                ""
            ).strip()
        ]


        if not available:

            return None


        return random.choice(
            available
        )


    def add_fact(
        self,
        text,
        category="custom"
    ):

        text = text.strip()


        if not text:

            return False


        self.data.setdefault(
            "facts",
            []
        )


        self.data["facts"].append(
            {
                "text": text,
                "category": category,
                "enabled": True
            }
        )


        self.save()

        return True